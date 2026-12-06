"""Cross-task replay, aggregate benchmark quality reporting, and reproducible export (Phase 4)."""

from __future__ import annotations

import hashlib
import itertools
import json
import re
import shutil
import tempfile
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

from harbor.lint import lint_task
from harbor.models.task.config import TaskConfig
from pydantic import BaseModel, Field

from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL
from reposmith.pipeline.diversity import (
    PatchDisjointnessResult,
    _tokens,
    check_patch_disjointness,
)
from reposmith.pipeline.models import FactoryRunManifest, TaskRunCheckpoint
from reposmith.pipeline.test_improvement import TestImprovementReport
from reposmith.sandbox.docker_guard import validate_task_package_security
from reposmith.sandbox.git_workspace import resolve_workspace_repo
from reposmith.sandbox.subprocess_utils import run_hidden
from reposmith.schemas import TaskLifecycleState
from reposmith.validation.harbor_runner import HarborRunner, HarborValidationReport
from reposmith.validation.mutation import MutationReport, _prepare_isolated_tree

_TRACKED_TASK_RELPATHS = (
    "instruction.md",
    "task.toml",
    "environment/Dockerfile",
    "solution/solve.sh",
    "solution/solution.patch",
    "tests/test.sh",
    "tests/fail_to_pass.json",
    "tests/pass_to_pass.json",
)
_DIFF_ADDED_RE = re.compile(r"^\+[^+]")
_DIFF_REMOVED_RE = re.compile(r"^-[^-]")


def compute_task_artifact_hashes(task_dir: Path) -> dict[str, str]:
    """Compute SHA-256 hashes of all core and test files inside a Harbor task package."""
    hashes: dict[str, str] = {}
    for rel in _TRACKED_TASK_RELPATHS:
        f = task_dir / rel
        if f.is_file():
            hashes[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    for tf in sorted((task_dir / "tests").glob("test_*.py")):
        if tf.is_file():
            hashes[f"tests/{tf.name}"] = hashlib.sha256(tf.read_bytes()).hexdigest()
    return hashes


def _read_patch_stats(patch_text: str) -> tuple[list[str], list[str], int, int]:
    files: list[str] = []
    added = 0
    removed = 0
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            p = line[6:].strip()
            if p != "/dev/null" and p not in files:
                files.append(p)
        elif _DIFF_ADDED_RE.match(line):
            added += 1
        elif _DIFF_REMOVED_RE.match(line):
            removed += 1
    components = sorted(
        {
            f.removeprefix("src/").removesuffix(".py").replace("/", ".")
            for f in files
        }
    )
    return files, components, added, removed


def _verify_independent_patch_apply(
    *,
    repo_dir: Path,
    base_commit: str,
    patch_path: Path,
) -> tuple[bool, str]:
    scratch = Path(tempfile.gettempdir()) / f"rs-chk-{uuid4().hex[:8]}"
    try:
        _prepare_isolated_tree(repo_dir, base_commit, scratch)
        proc = run_hidden(
            [
                "git",
                "apply",
                "--check",
                "--ignore-whitespace",
                "--whitespace=nowarn",
                str(patch_path.resolve()),
            ],
            cwd=scratch,
            timeout_sec=20.0,
        )
        if proc.returncode != 0:
            return False, (proc.stderr or proc.stdout).strip()
        return True, "clean"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


class TaskReplayResult(BaseModel):
    """Cross-task replay outcome for a single exported/packaged Harbor task."""

    task_slug: str
    task_dir: str
    base_commit: str
    commit_matches_pinned: bool
    patch_applies_independently: bool
    patch_apply_detail: str = ""
    lint_findings: list[str] = Field(default_factory=list)
    security_findings: list[str] = Field(default_factory=list)
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    prior_manifest_hash_match: bool | None = None
    harbor_executed: bool = False
    harbor_passed: bool | None = None
    nop_rewards: list[float | None] = Field(default_factory=list)
    oracle_rewards: list[float | None] = Field(default_factory=list)
    manifest_path: str | None = None
    duration_sec: float = 0.0
    passed: bool = False


class CrossTaskReplayReport(BaseModel):
    """Aggregate cross-task verification confirming independence and Harbor parity."""

    run_id: str
    tasks_dir: str
    expected_base_commit: str
    task_count: int
    passed_count: int
    patch_disjointness: PatchDisjointnessResult
    overall_passed: bool
    duration_sec: float
    tasks: list[TaskReplayResult] = Field(default_factory=list)
    report_path: str = ""
    summary: str = ""
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _find_latest_harbor_manifest(
    evidence_root: Path, slug: str
) -> tuple[HarborValidationReport | None, dict[str, str]]:
    task_ev = evidence_root / slug
    if not task_ev.is_dir():
        return None, {}
    manifests = sorted(
        task_ev.glob("val-*/manifest.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for mpath in manifests:
        try:
            raw = json.loads(mpath.read_text(encoding="utf-8"))
            rep = HarborValidationReport.model_validate(raw["report"])
            hashes = {str(k): str(v) for k, v in raw.get("artifact_hashes", {}).items()}
            if rep.overall_passed:
                return rep, hashes
        except Exception:
            continue
    return None, {}


_TModel = TypeVar("_TModel", bound=BaseModel)


def _find_latest_json(paths: list[Path], model: type[_TModel]) -> _TModel | None:
    for p in sorted(paths, key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            return model.model_validate_json(p.read_text(encoding="utf-8"))
        except Exception:
            continue
    return None


def _fmt_score(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.2%}"


def replay_benchmark(
    tasks_dir: Path,
    *,
    evidence_root: Path,
    workspaces_root: Path,
    expected_base_commit: str = DEFAULT_BASE_COMMIT,
    run_harbor: bool = True,
    harbor_repeats: int = 1,
    skip_unchanged_harbor: bool = False,
    run_id: str | None = None,
    progress_callback: Callable[[str], None] | None = None,
) -> CrossTaskReplayReport:
    """Independently replay and verify all Harbor task packages in tasks_dir."""
    t0 = time.monotonic()
    resolved_tasks = tasks_dir.resolve()

    task_dirs = sorted(
        p for p in resolved_tasks.iterdir() if p.is_dir() and (p / "task.toml").is_file()
    )
    effective_run_id = run_id or (
        f"replay-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
    )
    ev_dir = evidence_root.resolve() / "benchmark" / effective_run_id
    ev_dir.mkdir(parents=True, exist_ok=True)
    report_path = ev_dir / "replay_report.json"

    patches_by_slug: dict[str, str] = {}
    for td in task_dirs:
        pp = td / "solution" / "solution.patch"
        if pp.is_file():
            patches_by_slug[td.name] = pp.read_text(encoding="utf-8", errors="ignore")
    disjoint = check_patch_disjointness(patches_by_slug)

    runner = HarborRunner(evidence_root=evidence_root.resolve())
    results: list[TaskReplayResult] = []

    for idx, td in enumerate(task_dirs, start=1):
        tt0 = time.monotonic()
        slug = td.name
        if progress_callback:
            progress_callback(f"[replay {idx}/{len(task_dirs)}] Checking {slug}...")

        cfg = TaskConfig.model_validate_toml((td / "task.toml").read_text(encoding="utf-8"))
        base_commit = str(cfg.metadata.get("base_commit", ""))
        commit_ok = base_commit == expected_base_commit
        repo_url = str(cfg.metadata.get("repository", ""))
        repo_dir = resolve_workspace_repo(workspaces_root, repo_url or None)

        patch_path = td / "solution" / "solution.patch"
        apply_ok, apply_detail = (
            _verify_independent_patch_apply(
                repo_dir=repo_dir,
                base_commit=base_commit or expected_base_commit,
                patch_path=patch_path,
            )
            if patch_path.is_file()
            else (False, "solution.patch missing")
        )
        lints = [f"[{f.rule}] {f.path}: {f.message}" for f in lint_task(td)]
        sec = validate_task_package_security(td)
        hashes = compute_task_artifact_hashes(td)

        prior_rep, prior_hashes = _find_latest_harbor_manifest(evidence_root.resolve(), slug)
        hash_match: bool | None = None
        if prior_hashes:
            hash_match = all(
                hashes.get(k) == v for k, v in prior_hashes.items() if k in hashes
            )

        hb_executed = False
        hb_passed: bool | None = None
        nop_r: list[float | None] = []
        ora_r: list[float | None] = []
        hb_manifest: str | None = None

        if run_harbor and commit_ok and apply_ok and not lints and sec.passed:
            if (
                skip_unchanged_harbor
                and prior_rep is not None
                and hash_match is True
                and prior_rep.repeats >= harbor_repeats
            ):
                hb_executed = False
                hb_passed = prior_rep.overall_passed
                nop_r = [t.reward for t in prior_rep.nop_trials]
                ora_r = [t.reward for t in prior_rep.oracle_trials]
                hb_manifest = prior_rep.manifest_path
                if progress_callback:
                    progress_callback(
                        f"[replay] {slug}: reused verified manifest "
                        f"(hashes matched, k={prior_rep.repeats})"
                    )
            else:
                h_rep = runner.validate_task(
                    td,
                    repeats=harbor_repeats,
                    delete_env=True,
                    timeout_sec=900.0,
                    progress_callback=progress_callback,
                )
                hb_executed = True
                hb_passed = h_rep.overall_passed
                nop_r = [t.reward for t in h_rep.nop_trials]
                ora_r = [t.reward for t in h_rep.oracle_trials]
                hb_manifest = h_rep.manifest_path

        task_ok = (
            commit_ok
            and apply_ok
            and not lints
            and sec.passed
            and (hb_passed is True if run_harbor else True)
        )
        results.append(
            TaskReplayResult(
                task_slug=slug,
                task_dir=str(td),
                base_commit=base_commit,
                commit_matches_pinned=commit_ok,
                patch_applies_independently=apply_ok,
                patch_apply_detail=apply_detail,
                lint_findings=lints,
                security_findings=sec.findings,
                artifact_hashes=hashes,
                prior_manifest_hash_match=hash_match,
                harbor_executed=hb_executed,
                harbor_passed=hb_passed,
                nop_rewards=nop_r,
                oracle_rewards=ora_r,
                manifest_path=hb_manifest,
                duration_sec=round(time.monotonic() - tt0, 3),
                passed=task_ok,
            )
        )

    passed_count = sum(1 for r in results if r.passed)
    overall = len(results) > 0 and passed_count == len(results) and disjoint.is_disjoint
    duration_sec = round(time.monotonic() - t0, 3)
    summary = (
        f"Cross-task replay {'PASSED' if overall else 'FAILED'}: "
        f"{passed_count}/{len(results)} tasks passed, "
        f"disjoint_patches={disjoint.is_disjoint} in {duration_sec:.2f}s"
    )
    report = CrossTaskReplayReport(
        run_id=effective_run_id,
        tasks_dir=str(resolved_tasks),
        expected_base_commit=expected_base_commit,
        task_count=len(results),
        passed_count=passed_count,
        patch_disjointness=disjoint,
        overall_passed=overall,
        duration_sec=duration_sec,
        tasks=results,
        report_path=str(report_path),
        summary=summary,
    )
    report_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report


class TaskQualityEntry(BaseModel):
    """Comprehensive measured telemetry and quality record for one benchmark task."""

    task_slug: str
    feature_category: str
    difficulty: str
    target_files: list[str]
    affected_components: list[str]
    patch_lines_added: int
    patch_lines_removed: int
    nop_rewards: list[float | None] = Field(default_factory=list)
    oracle_rewards: list[float | None] = Field(default_factory=list)
    feature_passed: int = 0
    feature_total: int = 0
    regression_passed: int = 0
    regression_failed: int = 0
    mutation_score_before: float | None = None
    mutation_score_after: float | None = None
    mutants_killed: int = 0
    mutants_survived: int = 0
    mutants_invalid: int = 0
    mutants_timed_out: int = 0
    mutants_suspected_equivalent: int = 0
    excluded_justification: str = "None (no mutants excluded)"
    repair_iterations: int = 0
    llm_total_tokens: int = 0
    generation_duration_sec: float = 0.0
    validation_duration_sec: float = 0.0
    security_findings: list[str] = Field(default_factory=list)
    harbor_lint_findings: list[str] = Field(default_factory=list)
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    accepted: bool = False
    status_reason: str = ""


class BenchmarkQualityReport(BaseModel):
    """Aggregate machine-readable benchmark quality, diversity, and provenance report."""

    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    upstream_url: str = DEFAULT_UPSTREAM_URL
    base_commit: str = DEFAULT_BASE_COMMIT
    harbor_version: str = "0.25.0"
    total_tasks: int = 0
    accepted_tasks: int = 0
    rejected_candidates_in_runs: int = 0
    distinct_components: list[str] = Field(default_factory=list)
    distinct_target_files: list[str] = Field(default_factory=list)
    pairwise_max_jaccard: float = 0.0
    patch_disjointness: PatchDisjointnessResult
    all_nop_zero: bool = False
    all_oracle_one: bool = False
    mean_mutation_score_before: float | None = None
    mean_mutation_score_after: float | None = None
    min_mutation_score_after: float | None = None
    total_llm_tokens_across_tasks: int = 0
    tasks: list[TaskQualityEntry] = Field(default_factory=list)
    rejected_candidate_notes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    json_path: str = ""
    markdown_path: str = ""


def _collect_run_metrics_by_slug(runs_dir: Path) -> tuple[dict[str, tuple[int, float]], list[str]]:
    """Aggregate LLM tokens, duration, and rejected candidate notes from checkpoint runs."""
    metrics: dict[str, tuple[int, float]] = {}
    rejected_notes: list[str] = []
    if not runs_dir.is_dir():
        return metrics, rejected_notes

    for mpath in sorted(runs_dir.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime):
        try:
            manifest = FactoryRunManifest.model_validate_json(mpath.read_text(encoding="utf-8"))
        except Exception:
            continue
        for dec in manifest.critic_decisions:
            if not dec.accepted and dec.rejection_reason:
                note = f"{manifest.run_id} critic {dec.candidate_id}: {dec.rejection_reason}"
                if note not in rejected_notes:
                    rejected_notes.append(note)
        for tid in manifest.task_ids:
            cpath = mpath.parent / f"{tid}.json"
            if not cpath.is_file():
                continue
            try:
                cp = TaskRunCheckpoint.model_validate_json(cpath.read_text(encoding="utf-8"))
            except Exception:
                continue
            tokens = sum(s.tokens_used for s in cp.stage_records)
            dur = round(sum(s.duration_sec for s in cp.stage_records), 3)
            if cp.stage == TaskLifecycleState.ACCEPTED and cp.slug:
                metrics[cp.slug] = (tokens, dur)
            elif cp.stage == TaskLifecycleState.REJECTED:
                reason = cp.error_history[-1] if cp.error_history else "rejected in factory"
                rejected_notes.append(f"{manifest.run_id} {tid} ({cp.slug}): {reason}")
    return metrics, rejected_notes


def build_benchmark_quality_report(
    tasks_dir: Path,
    *,
    evidence_root: Path,
    runs_dir: Path,
    out_dir: Path,
) -> BenchmarkQualityReport:
    """Build JSON + Markdown quality reports covering all benchmark tasks and diversity."""
    resolved_tasks = tasks_dir.resolve()
    ev_root = evidence_root.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    json_out = out_dir / "benchmark_quality_report.json"
    md_out = out_dir / "BENCHMARK_QUALITY_REPORT.md"

    run_metrics, rejected_notes = _collect_run_metrics_by_slug(runs_dir.resolve())
    task_dirs = sorted(
        p for p in resolved_tasks.iterdir() if p.is_dir() and (p / "task.toml").is_file()
    )

    patches_by_slug: dict[str, str] = {}
    instructions_by_slug: dict[str, str] = {}
    entries: list[TaskQualityEntry] = []
    all_components: set[str] = set()
    all_files: set[str] = set()
    harbor_ver = "0.25.0"

    for td in task_dirs:
        slug = td.name
        cfg = TaskConfig.model_validate_toml((td / "task.toml").read_text(encoding="utf-8"))
        difficulty = str(cfg.metadata.get("difficulty", "medium"))
        inst_text = (td / "instruction.md").read_text(encoding="utf-8", errors="ignore")
        instructions_by_slug[slug] = inst_text
        patch_text = (td / "solution" / "solution.patch").read_text(
            encoding="utf-8", errors="ignore"
        )
        patches_by_slug[slug] = patch_text
        t_files, comps, p_add, p_rem = _read_patch_stats(patch_text)
        all_files.update(t_files)
        all_components.update(comps)

        lints = [f"[{f.rule}] {f.path}: {f.message}" for f in lint_task(td)]
        sec = validate_task_package_security(td)
        hashes = compute_task_artifact_hashes(td)
        f2p_raw = (td / "tests" / "fail_to_pass.json").read_text(encoding="utf-8")
        f2p_total = len(json.loads(f2p_raw))

        val_rep, _ = _find_latest_harbor_manifest(ev_root, slug)
        if val_rep is not None:
            harbor_ver = val_rep.harbor_version
        imp_rep = _find_latest_json(
            list((ev_root / slug / "improvement").glob("*/improvement_report.json"))
            if (ev_root / slug / "improvement").is_dir()
            else [],
            TestImprovementReport,
        )
        mut_rep = _find_latest_json(
            list((ev_root / slug / "mutation").glob("*/mutation_report.json"))
            if (ev_root / slug / "mutation").is_dir()
            else [],
            MutationReport,
        )

        # Pull final mutation report referenced by improvement report if available
        final_mut: MutationReport | None = None
        if imp_rep is not None and imp_rep.final_mutation_report_path:
            fp = Path(imp_rep.final_mutation_report_path)
            if fp.is_file():
                final_mut = MutationReport.model_validate_json(fp.read_text(encoding="utf-8"))
        if final_mut is None:
            final_mut = mut_rep

        m_before = (
            imp_rep.initial_mutation_score
            if imp_rep is not None
            else (mut_rep.mutation_score_strict if mut_rep is not None else None)
        )
        m_after = (
            imp_rep.final_mutation_score
            if imp_rep is not None
            else (mut_rep.mutation_score_strict if mut_rep is not None else None)
        )

        gen_tokens, gen_dur = run_metrics.get(slug, (0, 0.0))
        imp_tokens = imp_rep.total_usage.total_tokens if imp_rep is not None else 0
        total_tokens = gen_tokens + imp_tokens
        val_dur = val_rep.duration_sec if val_rep is not None else 0.0

        nop_r = [t.reward for t in val_rep.nop_trials] if val_rep else []
        ora_r = [t.reward for t in val_rep.oracle_trials] if val_rep else []
        feat_pass = (
            val_rep.oracle_trials[0].feature_passed
            if val_rep and val_rep.oracle_trials
            else 0
        )
        reg_pass = (
            val_rep.oracle_trials[0].regression_passed
            if val_rep and val_rep.oracle_trials
            else 0
        )
        reg_fail = (
            val_rep.oracle_trials[0].regression_failed
            if val_rep and val_rep.oracle_trials
            else 0
        )

        killed = final_mut.killed if final_mut else (imp_rep.final_killed if imp_rep else 0)
        survived = final_mut.survived if final_mut else (imp_rep.final_survived if imp_rep else 0)
        invalid = final_mut.invalid if final_mut else 0
        timed_out = final_mut.timed_out if final_mut else 0
        equiv = final_mut.suspected_equivalent if final_mut else 0

        equiv_note = (
            "None (no mutants excluded)"
            if equiv == 0
            else f"{equiv} suspected_equivalent (shadowed definition in scope; never deleted)"
        )

        accepted = (
            val_rep is not None
            and val_rep.overall_passed
            and not lints
            and sec.passed
            and (m_after is not None and m_after >= 0.90)
        )
        reason = (
            "Accepted: Harbor NOP=0.0, Oracle=1.0, mutation>=90%, lint=0, security=0"
            if accepted
            else "Rejected/Pending: Check validation manifest or mutation target"
        )

        entries.append(
            TaskQualityEntry(
                task_slug=slug,
                feature_category=comps[0] if comps else "click",
                difficulty=difficulty,
                target_files=t_files,
                affected_components=comps,
                patch_lines_added=p_add,
                patch_lines_removed=p_rem,
                nop_rewards=nop_r,
                oracle_rewards=ora_r,
                feature_passed=feat_pass,
                feature_total=f2p_total,
                regression_passed=reg_pass,
                regression_failed=reg_fail,
                mutation_score_before=m_before,
                mutation_score_after=m_after,
                mutants_killed=killed,
                mutants_survived=survived,
                mutants_invalid=invalid,
                mutants_timed_out=timed_out,
                mutants_suspected_equivalent=equiv,
                excluded_justification=equiv_note,
                repair_iterations=len(imp_rep.iterations) if imp_rep else 0,
                llm_total_tokens=total_tokens,
                generation_duration_sec=gen_dur,
                validation_duration_sec=val_dur,
                security_findings=sec.findings,
                harbor_lint_findings=lints,
                artifact_hashes=hashes,
                accepted=accepted,
                status_reason=reason,
            )
        )

    disjoint = check_patch_disjointness(patches_by_slug)
    max_jacc = 0.0
    for s1, s2 in itertools.combinations(sorted(instructions_by_slug), 2):
        t1 = _tokens(f"{s1} {instructions_by_slug[s1]}")
        t2 = _tokens(f"{s2} {instructions_by_slug[s2]}")
        union = t1 | t2
        j = len(t1 & t2) / len(union) if union else 0.0
        max_jacc = max(max_jacc, j)

    befores = [e.mutation_score_before for e in entries if e.mutation_score_before is not None]
    afters = [e.mutation_score_after for e in entries if e.mutation_score_after is not None]

    report = BenchmarkQualityReport(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        harbor_version=harbor_ver,
        total_tasks=len(entries),
        accepted_tasks=sum(1 for e in entries if e.accepted),
        rejected_candidates_in_runs=len(rejected_notes),
        distinct_components=sorted(all_components),
        distinct_target_files=sorted(all_files),
        pairwise_max_jaccard=round(max_jacc, 3),
        patch_disjointness=disjoint,
        all_nop_zero=bool(entries) and all(
            e.nop_rewards and all(r == 0.0 for r in e.nop_rewards) for e in entries
        ),
        all_oracle_one=bool(entries) and all(
            e.oracle_rewards and all(r == 1.0 for r in e.oracle_rewards) for e in entries
        ),
        mean_mutation_score_before=round(sum(befores) / len(befores), 4) if befores else None,
        mean_mutation_score_after=round(sum(afters) / len(afters), 4) if afters else None,
        min_mutation_score_after=min(afters) if afters else None,
        total_llm_tokens_across_tasks=sum(e.llm_total_tokens for e in entries),
        tasks=entries,
        rejected_candidate_notes=rejected_notes[:25],
        limitations=[
            (
                "31,000 upstream @pytest.mark.stress cases in tests/test_stream_lifecycle.py "
                "remain deselected by Click pyproject.toml defaults."
            ),
            (
                "pytest-json-ctrf aggregates parametrized regression functions into "
                "562 entries (556 passed, 6 skipped on Linux containers)."
            ),
            (
                "Mutation testing proves tests reject specific syntactic AST perturbations, "
                "not exhaustive semantic equivalence."
            ),
        ],
        json_path=str(json_out),
        markdown_path=str(md_out),
    )
    json_out.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    # Render clean human-readable Markdown summary
    md_lines = [
        "# RepoSmith Track 1 Benchmark Quality Report",
        "",
        f"- **Repository:** `{report.upstream_url}` @ `{report.base_commit}`",
        f"- **Harbor Version:** `{report.harbor_version}`",
        f"- **Accepted Tasks:** `{report.accepted_tasks}/{report.total_tasks}`",
        f"- **Distinct Components:** {', '.join(report.distinct_components)}",
        f"- **Patch Disjointness:** `{report.patch_disjointness.is_disjoint}` "
        f"(overlapping hunks: `{len(report.patch_disjointness.overlapping_hunks)}`)",
        f"- **Max Pairwise Spec Jaccard:** `{report.pairwise_max_jaccard:.3f}`",
        f"- **Mean Mutation Score:** "
        f"`{_fmt_score(report.mean_mutation_score_before)}` -> "
        f"`{_fmt_score(report.mean_mutation_score_after)}` "
        f"(min after: `{_fmt_score(report.min_mutation_score_after)}`)",
        f"- **All Harbor NOP = 0.0 / Oracle = 1.0:** "
        f"`{report.all_nop_zero}` / `{report.all_oracle_one}`",
        "",
        "## Per-Task Summary",
        "| Task | Component | Difficulty | Patch (+/-) | NOP | Oracle | Feature | "
        "Mutation Before -> After | Killed/Surv | Tokens | Accepted |",
        "|---|---|---|---:|---|---|---|---:|---|---:|---|",
    ]
    for e in entries:
        mb = f"{e.mutation_score_before:.2%}" if e.mutation_score_before is not None else "n/a"
        ma = f"{e.mutation_score_after:.2%}" if e.mutation_score_after is not None else "n/a"
        md_lines.append(
            f"| `{e.task_slug}` | `{e.feature_category}` | {e.difficulty} | "
            f"+{e.patch_lines_added}/-{e.patch_lines_removed} | {e.nop_rewards} | "
            f"{e.oracle_rewards} | {e.feature_passed}/{e.feature_total} | "
            f"{mb} -> {ma} | {e.mutants_killed}/{e.mutants_survived} | "
            f"{e.llm_total_tokens} | {'YES' if e.accepted else 'NO'} |"
        )
    md_lines.extend(
        [
            "",
            "## Documented Limitations",
            *[f"- {lim}" for lim in report.limitations],
        ]
    )
    md_out.write_text("\n".join(md_lines) + "\n", encoding="utf-8", newline="\n")
    return report


class BenchmarkExportManifest(BaseModel):
    """Submission-ready benchmark export metadata and verification proof on exported artifacts."""

    exported_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    export_dir: str
    archive_path: str | None = None
    upstream_url: str = DEFAULT_UPSTREAM_URL
    base_commit: str = DEFAULT_BASE_COMMIT
    harbor_version: str = "0.25.0"
    declared_models: list[str] = Field(default_factory=list)
    declared_tools: list[str] = Field(default_factory=list)
    task_slugs: list[str] = Field(default_factory=list)
    exported_hashes: dict[str, dict[str, str]] = Field(default_factory=dict)
    export_verification_passed: bool = False
    export_replay_report_path: str | None = None
    replay_commands: dict[str, str] = Field(default_factory=dict)
    manifest_path: str = ""
    quality_report_json: str = ""
    quality_report_md: str = ""
    replay_guide_path: str = ""


def _copy_clean_task_tree(src: Path, dst: Path) -> None:
    shutil.rmtree(dst, ignore_errors=True)
    for item in src.rglob("*"):
        if any(part in {"__pycache__", ".pytest_cache", ".mypy_cache"} for part in item.parts):
            continue
        rel = item.relative_to(src)
        target = dst / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)


def export_benchmark(
    tasks_dir: Path,
    *,
    export_dir: Path,
    evidence_root: Path,
    runs_dir: Path,
    workspaces_root: Path,
    verify_exported: bool = True,
    verify_harbor_replay: bool = True,
    harbor_repeats: int = 1,
    create_archive: bool = True,
    expected_base_commit: str = DEFAULT_BASE_COMMIT,
    declared_model: str = "gemini/gemini-3.5-flash-lite",
    progress_callback: Callable[[str], None] | None = None,
) -> BenchmarkExportManifest:
    """Assemble and verify a clean submission-ready benchmark bundle."""
    resolved_tasks = tasks_dir.resolve()
    resolved_export = export_dir.resolve()
    ev_root = evidence_root.resolve()

    task_dirs = sorted(
        p for p in resolved_tasks.iterdir() if p.is_dir() and (p / "task.toml").is_file()
    )
    if not task_dirs:
        raise FileNotFoundError(f"No Harbor tasks found under {resolved_tasks}")

    exp_tasks_dir = resolved_export / "tasks"
    exp_evidence_dir = resolved_export / "evidence"
    shutil.rmtree(exp_tasks_dir, ignore_errors=True)
    shutil.rmtree(exp_evidence_dir, ignore_errors=True)
    exp_tasks_dir.mkdir(parents=True, exist_ok=True)
    exp_evidence_dir.mkdir(parents=True, exist_ok=True)

    exported_hashes: dict[str, dict[str, str]] = {}
    replay_cmds: dict[str, str] = {}
    slugs: list[str] = []

    for td in task_dirs:
        slug = td.name
        slugs.append(slug)
        dst_task = exp_tasks_dir / slug
        _copy_clean_task_tree(td, dst_task)
        exported_hashes[slug] = compute_task_artifact_hashes(dst_task)
        replay_cmds[slug] = (
            f"harbor run -p tasks/{slug} -a nop -k 1 -o jobs/{slug}_nop --no-delete -y && "
            f"harbor run -p tasks/{slug} -a oracle -k 1 -o jobs/{slug}_oracle --no-delete -y"
        )

        # Copy curated evidence logs & JSONs (omitting bulky temp/staged folders)
        dst_ev = exp_evidence_dir / slug
        dst_ev.mkdir(parents=True, exist_ok=True)
        val_rep, _ = _find_latest_harbor_manifest(ev_root, slug)
        if val_rep is not None and val_rep.evidence_dir:
            src_val = Path(val_rep.evidence_dir)
            if src_val.is_dir():
                for fname in ("manifest.json", "harbor_nop_cli.log", "harbor_oracle_cli.log"):
                    fp = src_val / fname
                    if fp.is_file():
                        shutil.copy2(fp, dst_ev / fname)
        imp_files = sorted(
            (ev_root / slug / "improvement").glob("*/improvement_report.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if imp_files:
            shutil.copy2(imp_files[0], dst_ev / "improvement_report.json")
            diff_p = imp_files[0].parent / "test_improvement.patch"
            if diff_p.is_file():
                shutil.copy2(diff_p, dst_ev / "test_improvement.patch")

    quality_rep = build_benchmark_quality_report(
        exp_tasks_dir,
        evidence_root=ev_root,
        runs_dir=runs_dir.resolve(),
        out_dir=resolved_export,
    )

    replay_md = resolved_export / "REPLAY.md"
    replay_lines = [
        "# RepoSmith Track 1 Benchmark Replay & Setup Guide",
        "",
        "## Clean-Machine Prerequisites",
        "- Python 3.11+ (`3.13` tested), Git, Docker Desktop / Engine (Linux containers), "
        "and `harbor==0.25.0` on PATH.",
        "- Set `HARBOR_TELEMETRY=0` on Windows to suppress Harbor telemetry console pop-ups.",
        "",
        "## Single-Command Batch Replay (via RepoSmith)",
        "```bash",
        f"reposmith replay --tasks-dir {exp_tasks_dir} --repeats {harbor_repeats}",
        "```",
        "",
        "## Direct Harbor CLI Per-Task Verification",
        *[f"### `{s}`\n```bash\n{replay_cmds[s]}\n```" for s in slugs],
        "",
        "## Declared Models & Tools",
        f"- **LLM Model:** `{declared_model}`",
        "- **Harness & Verifier:** `harbor==0.25.0`, `pytest==9.2.0`, `pytest-json-ctrf==0.3.5`",
        f"- **Pinned Target Repository:** `{DEFAULT_UPSTREAM_URL}` @ `{DEFAULT_BASE_COMMIT}`",
    ]
    replay_md.write_text("\n".join(replay_lines) + "\n", encoding="utf-8", newline="\n")

    exp_ok = True
    exp_replay_path: str | None = None
    if verify_exported:
        if progress_callback:
            progress_callback(f"[export] Verifying exported bundle directly at {exp_tasks_dir}...")
        rep_out = replay_benchmark(
            exp_tasks_dir,
            evidence_root=ev_root,
            workspaces_root=workspaces_root.resolve(),
            expected_base_commit=expected_base_commit,
            run_harbor=verify_harbor_replay,
            harbor_repeats=harbor_repeats,
            skip_unchanged_harbor=False,
            progress_callback=progress_callback,
        )
        exp_replay_path = rep_out.report_path
        hash_integrity_ok = all(
            t.artifact_hashes == exported_hashes.get(t.task_slug, {})
            for t in rep_out.tasks
        )
        exp_ok = rep_out.overall_passed and hash_integrity_ok
        (resolved_export / "export_verification.json").write_text(
            rep_out.model_dump_json(indent=2), encoding="utf-8"
        )

    zip_path = resolved_export.parent / "reposmith-track1-benchmark.zip"
    archive_path_str: str | None = str(zip_path) if create_archive else None

    manifest_path = resolved_export / "benchmark_manifest.json"
    exp_manifest = BenchmarkExportManifest(
        export_dir=str(resolved_export),
        archive_path=archive_path_str,
        harbor_version=quality_rep.harbor_version,
        declared_models=[declared_model],
        declared_tools=[
            "git",
            "docker",
            "harbor==0.25.0",
            "pytest==9.2.0",
            "pytest-json-ctrf==0.3.5",
        ],
        task_slugs=slugs,
        exported_hashes=exported_hashes,
        export_verification_passed=exp_ok,
        export_replay_report_path=exp_replay_path,
        replay_commands=replay_cmds,
        manifest_path=str(manifest_path),
        quality_report_json=quality_rep.json_path,
        quality_report_md=quality_rep.markdown_path,
        replay_guide_path=str(replay_md),
    )
    manifest_path.write_text(exp_manifest.model_dump_json(indent=2), encoding="utf-8")

    if create_archive:
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(resolved_export.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=item.relative_to(resolved_export).as_posix())
    return exp_manifest
