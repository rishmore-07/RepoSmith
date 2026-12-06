"""Reusable bounded adversarial test improvement pipeline (Phase 3.1 / Phase 4 USP)."""

from __future__ import annotations

import difflib
import json
import shutil
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from harbor.lint import lint_task
from harbor.models.task.config import TaskConfig
from pydantic import BaseModel, Field

from reposmith.agents.test_repair_agent import (
    AdversarialTestRepairAgent,
    analyze_mutation_gaps,
    summarize_public_patch_contract,
)
from reposmith.agents.worktree_ops import (
    parse_collected_node_ids,
    parse_pytest_counts,
    resolve_repo_test_python,
    run_pytest_in_worktree,
)
from reposmith.providers import ProviderClient, TokenUsage
from reposmith.sandbox.git_workspace import resolve_workspace_repo
from reposmith.schemas import ensure_within_root
from reposmith.validation.harbor_runner import HarborRunner
from reposmith.validation.mutation import (
    MutationReport,
    MutationRunner,
    TestWeakness,
    _apply_patch_clean,
    _prepare_isolated_tree,
)


class ImprovementIterationRecord(BaseModel):
    """Telemetry and outcome for a single bounded test-improvement iteration."""

    iteration: int
    before_score_strict: float
    after_score_strict: float
    killed_before: int
    killed_after: int
    survived_before: int
    survived_after: int
    accepted: bool
    oracle_passed: bool
    baseline_failed_all: bool
    test_node_count: int = 0
    duration_sec: float = 0.0
    usage: TokenUsage = Field(default_factory=TokenUsage)
    reasoning_summary: str = ""
    gaps_targeted: list[str] = Field(default_factory=list)
    mutation_report_path: str = ""
    diagnostic_note: str = ""


class TestImprovementReport(BaseModel):
    """Complete before/after evidence report for adversarial test improvement."""

    run_id: str
    task_slug: str
    task_dir: str
    base_commit: str
    target_score: float
    max_iterations: int
    target_reached: bool
    tests_modified: bool
    initial_mutation_score: float
    final_mutation_score: float
    score_delta: float
    initial_killed: int
    final_killed: int
    initial_survived: int
    final_survived: int
    initial_suspected_equivalent: int
    final_suspected_equivalent: int
    initial_mutation_report_path: str
    final_mutation_report_path: str
    harbor_validated: bool = False
    harbor_passed: bool | None = None
    harbor_nop_rewards: list[float | None] = Field(default_factory=list)
    harbor_oracle_rewards: list[float | None] = Field(default_factory=list)
    harbor_manifest_path: str | None = None
    lint_findings: list[str] = Field(default_factory=list)
    total_usage: TokenUsage = Field(default_factory=TokenUsage)
    duration_sec: float = 0.0
    iterations: list[ImprovementIterationRecord] = Field(default_factory=list)
    remaining_weaknesses: list[TestWeakness] = Field(default_factory=list)
    evidence_dir: str = ""
    report_path: str = ""
    test_diff_path: str = ""
    summary: str = ""
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _verify_tests_differential_isolated(
    *,
    repo_dir: Path,
    base_commit: str,
    patch_text: str,
    test_rel_path: str,
    test_code: str,
    python_exe: Path,
    timeout_sec: float = 60.0,
) -> tuple[bool, bool, list[str], str]:
    """Verify candidate test compiles, collects cleanly, fails all NOP tests, passes Oracle."""
    scratch = Path(tempfile.gettempdir()) / f"rs-imp-chk-{uuid4().hex[:8]}"
    try:
        nop_dir = scratch / "nop"
        _prepare_isolated_tree(repo_dir, base_commit, nop_dir)
        test_file = nop_dir / test_rel_path
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text(test_code, encoding="utf-8", newline="\n")

        # 1. Collection check
        rc_col, col_out = run_pytest_in_worktree(
            worktree_dir=nop_dir,
            python_exe=python_exe,
            targets=[test_rel_path],
            collect_only=True,
            timeout_sec=timeout_sec,
        )
        if rc_col != 0:
            return False, False, [], f"pytest collection failed (rc={rc_col}):\n{col_out[-800:]}"
        node_ids = parse_collected_node_ids(col_out)
        if not node_ids:
            return False, False, [], f"No pytest test functions collected:\n{col_out[-400:]}"

        # 2. Unsolved baseline (NOP): EVERY test in fail_to_pass must fail
        rc_nop, nop_out = run_pytest_in_worktree(
            worktree_dir=nop_dir,
            python_exe=python_exe,
            targets=[test_rel_path],
            verbose=True,
            timeout_sec=timeout_sec,
        )
        nop_counts = parse_pytest_counts(nop_out)
        nop_failed_all = (
            rc_nop != 0
            and nop_counts["passed"] == 0
            and nop_counts["skipped"] == 0
            and (nop_counts["failed"] + nop_counts["error"]) >= len(node_ids)
        )
        if not nop_failed_all:
            passing = [
                ln.strip()
                for ln in nop_out.splitlines()
                if " PASSED " in ln or ln.strip().endswith("PASSED")
            ]
            return (
                False,
                False,
                node_ids,
                f"Baseline (NOP) unexpectedly passed {nop_counts['passed']} test(s) {passing}. "
                "Every feature test MUST fail on the unsolved base commit.",
            )

        # 3. Oracle patched solution: EVERY test must pass
        ora_dir = scratch / "oracle"
        shutil.copytree(nop_dir, ora_dir)
        _apply_patch_clean(ora_dir, patch_text)
        rc_ora, ora_out = run_pytest_in_worktree(
            worktree_dir=ora_dir,
            python_exe=python_exe,
            targets=[test_rel_path],
            verbose=True,
            timeout_sec=timeout_sec,
        )
        ora_counts = parse_pytest_counts(ora_out)
        oracle_ok = (
            rc_ora == 0
            and ora_counts["passed"] == len(node_ids)
            and ora_counts["failed"] == 0
            and ora_counts["error"] == 0
        )
        if not oracle_ok:
            return (
                True,
                False,
                node_ids,
                f"Oracle reference solution failed improved tests "
                f"(passed={ora_counts['passed']}/{len(node_ids)}, rc={rc_ora}):\n"
                f"{ora_out[-1000:]}",
            )
        return True, True, node_ids, "Differential baseline-fail / oracle-pass verified."
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


class TestImprovementPipeline:
    """Reusable bounded adversarial test repair loop backed by MutationRunner & HarborRunner."""

    __test__ = False

    def __init__(
        self,
        *,
        client: ProviderClient,
        evidence_root: Path,
        workspaces_root: Path,
    ) -> None:
        self.client = client
        self.evidence_root = evidence_root.resolve()
        self.workspaces_root = workspaces_root.resolve()
        self.evidence_root.mkdir(parents=True, exist_ok=True)
        self.repair_agent = AdversarialTestRepairAgent(client)
        self.mut_runner = MutationRunner(
            evidence_root=self.evidence_root,
            workspaces_root=self.workspaces_root,
        )
        self.harbor_runner = HarborRunner(evidence_root=self.evidence_root)

    def improve_task(
        self,
        task_dir: Path,
        *,
        target_score: float = 0.90,
        max_iterations: int = 3,
        workers: int = 4,
        max_mutants: int = 30,
        timeout_sec: float = 30.0,
        run_final_harbor: bool = True,
        harbor_repeats: int = 1,
        initial_mutation_report_path: Path | None = None,
        run_id: str | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> TestImprovementReport:
        t0 = time.monotonic()
        resolved_task = task_dir.resolve()
        slug = resolved_task.name
        cfg = TaskConfig.model_validate_toml(
            (resolved_task / "task.toml").read_text(encoding="utf-8")
        )
        base_commit = str(cfg.metadata.get("base_commit", ""))
        instruction_md = (resolved_task / "instruction.md").read_text(encoding="utf-8")
        patch_text = (resolved_task / "solution" / "solution.patch").read_text(encoding="utf-8")

        repo_url = str(cfg.metadata.get("repository", ""))
        repo_dir = resolve_workspace_repo(self.workspaces_root, repo_url or None)
        python_exe = resolve_repo_test_python(self.workspaces_root, repo_dir)

        test_candidates = sorted((resolved_task / "tests").glob("test_*.py"))
        if not test_candidates:
            raise FileNotFoundError(f"No test_*.py file found under {resolved_task / 'tests'}")
        task_test_file = test_candidates[0]
        test_rel_path = f"tests/{task_test_file.name}"
        initial_test_code = task_test_file.read_text(encoding="utf-8")

        effective_run_id = run_id or (
            f"imp-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
        )
        ev_dir = ensure_within_root(
            self.evidence_root, Path(slug) / "improvement" / effective_run_id
        )
        ev_dir.mkdir(parents=True, exist_ok=True)
        report_file = ev_dir / "improvement_report.json"
        diff_file = ev_dir / "test_improvement.patch"

        if initial_mutation_report_path and initial_mutation_report_path.is_file():
            if progress_callback:
                progress_callback(
                    f"[init] Loading existing mutation report: {initial_mutation_report_path}"
                )
            initial_mut = MutationReport.model_validate_json(
                initial_mutation_report_path.read_text(encoding="utf-8")
            )
        else:
            if progress_callback:
                progress_callback("[init] Running baseline mutation test pass...")
            initial_mut = self.mut_runner.run_task_mutation(
                resolved_task,
                workers=workers,
                max_mutants=max_mutants,
                timeout_sec=timeout_sec,
                progress_callback=progress_callback,
            )

        best_mut = initial_mut
        best_test_code = initial_test_code
        contract_notes = summarize_public_patch_contract(patch_text)
        total_usage = TokenUsage()
        iterations: list[ImprovementIterationRecord] = []
        diagnostic_feedback: str | None = None
        last_failed_code: str | None = None
        tests_modified = False

        if best_mut.mutation_score_strict < target_score and best_mut.survived > 0:
            for it in range(1, max_iterations + 1):
                it_t0 = time.monotonic()
                gaps = analyze_mutation_gaps(best_mut)
                if not gaps:
                    break
                if progress_callback:
                    progress_callback(
                        f"[iter {it}/{max_iterations}] Invoking AdversarialTestRepairAgent "
                        f"on {len(gaps)} surviving mutant gap(s)..."
                    )

                draft, _ast_nodes, usage = self.repair_agent.propose_repair(
                    task_slug=slug,
                    instruction_md=instruction_md,
                    public_contract_notes=contract_notes,
                    current_test_path=test_rel_path,
                    current_test_code=best_test_code,
                    previous_failed_test_code=last_failed_code,
                    report=best_mut,
                    gaps=gaps,
                    diagnostic_feedback=diagnostic_feedback,
                    iteration=it,
                )
                total_usage = TokenUsage(
                    prompt_tokens=total_usage.prompt_tokens + usage.prompt_tokens,
                    completion_tokens=total_usage.completion_tokens + usage.completion_tokens,
                    total_tokens=total_usage.total_tokens + usage.total_tokens,
                )

                # Differential verify candidate test code BEFORE running mutation pass
                nop_ok, ora_ok, node_ids, diff_msg = _verify_tests_differential_isolated(
                    repo_dir=repo_dir,
                    base_commit=base_commit,
                    patch_text=patch_text,
                    test_rel_path=test_rel_path,
                    test_code=draft.improved_test_code,
                    python_exe=python_exe,
                    timeout_sec=max(timeout_sec, 45.0),
                )
                if not (nop_ok and ora_ok):
                    diagnostic_feedback = diff_msg
                    last_failed_code = draft.improved_test_code
                    iterations.append(
                        ImprovementIterationRecord(
                            iteration=it,
                            before_score_strict=best_mut.mutation_score_strict,
                            after_score_strict=best_mut.mutation_score_strict,
                            killed_before=best_mut.killed,
                            killed_after=best_mut.killed,
                            survived_before=best_mut.survived,
                            survived_after=best_mut.survived,
                            accepted=False,
                            oracle_passed=ora_ok,
                            baseline_failed_all=nop_ok,
                            test_node_count=len(node_ids),
                            duration_sec=round(time.monotonic() - it_t0, 3),
                            usage=usage,
                            reasoning_summary=draft.reasoning_summary,
                            gaps_targeted=draft.target_gaps_addressed,
                            diagnostic_note=diff_msg,
                        )
                    )
                    if progress_callback:
                        progress_callback(
                            f"[iter {it}] Candidate tests rejected before mutation run: {diff_msg}"
                        )
                    continue

                # Stage candidate package in temp dir to evaluate mutation score safely
                staged_dir = ev_dir / f"staged_iter_{it}"
                shutil.copytree(resolved_task, staged_dir, dirs_exist_ok=True)
                (staged_dir / "tests" / task_test_file.name).write_text(
                    draft.improved_test_code, encoding="utf-8", newline="\n"
                )
                (staged_dir / "tests" / "fail_to_pass.json").write_text(
                    json.dumps(node_ids, indent=2) + "\n", encoding="utf-8", newline="\n"
                )

                if progress_callback:
                    progress_callback(
                        f"[iter {it}] Differential check passed ({len(node_ids)} tests); "
                        "re-running mutation suite..."
                    )
                cand_mut = self.mut_runner.run_task_mutation(
                    staged_dir,
                    task_slug=slug,
                    workers=workers,
                    max_mutants=max_mutants,
                    timeout_sec=timeout_sec,
                    run_id=f"{effective_run_id}-iter{it}",
                    progress_callback=progress_callback,
                )

                improved = (
                    cand_mut.mutation_score_strict > best_mut.mutation_score_strict
                    or (
                        cand_mut.mutation_score_strict == best_mut.mutation_score_strict
                        and cand_mut.survived < best_mut.survived
                    )
                )
                if improved:
                    task_test_file.write_text(
                        draft.improved_test_code, encoding="utf-8", newline="\n"
                    )
                    (resolved_task / "tests" / "fail_to_pass.json").write_text(
                        json.dumps(node_ids, indent=2) + "\n", encoding="utf-8", newline="\n"
                    )
                    tests_modified = True
                    prev_score = best_mut.mutation_score_strict
                    prev_killed = best_mut.killed
                    prev_survived = best_mut.survived
                    best_mut = cand_mut
                    best_test_code = draft.improved_test_code
                    diagnostic_feedback = None
                    last_failed_code = None
                    note = (
                        f"Accepted improvement "
                        f"({prev_score:.2%} -> {cand_mut.mutation_score_strict:.2%})"
                    )
                else:
                    prev_score = best_mut.mutation_score_strict
                    prev_killed = best_mut.killed
                    prev_survived = best_mut.survived
                    diagnostic_feedback = (
                        f"Previous attempt yielded {cand_mut.mutation_score_strict:.2%} "
                        f"(survived={cand_mut.survived}), not better than {prev_score:.2%}. "
                        "Focus assertions on the remaining surviving mutants."
                    )
                    note = diagnostic_feedback

                iterations.append(
                    ImprovementIterationRecord(
                        iteration=it,
                        before_score_strict=prev_score,
                        after_score_strict=cand_mut.mutation_score_strict,
                        killed_before=prev_killed,
                        killed_after=cand_mut.killed,
                        survived_before=prev_survived,
                        survived_after=cand_mut.survived,
                        accepted=improved,
                        oracle_passed=ora_ok,
                        baseline_failed_all=nop_ok,
                        test_node_count=len(node_ids),
                        duration_sec=round(time.monotonic() - it_t0, 3),
                        usage=usage,
                        reasoning_summary=draft.reasoning_summary,
                        gaps_targeted=draft.target_gaps_addressed,
                        mutation_report_path=cand_mut.report_path,
                        diagnostic_note=note,
                    )
                )
                if progress_callback:
                    progress_callback(f"[iter {it}] {note}")

                if best_mut.mutation_score_strict >= target_score and best_mut.survived == 0:
                    break
                if best_mut.mutation_score_strict >= target_score:
                    break

        patch_diff = "".join(
            difflib.unified_diff(
                initial_test_code.splitlines(keepends=True),
                best_test_code.splitlines(keepends=True),
                fromfile=f"a/{test_rel_path}",
                tofile=f"b/{test_rel_path}",
            )
        )
        diff_file.write_text(patch_diff, encoding="utf-8", newline="\n")

        lint_findings = [
            f"[{f.rule}] {f.path}: {f.message}" for f in lint_task(resolved_task)
        ]

        harbor_validated = False
        harbor_passed: bool | None = None
        harbor_nop_rewards: list[float | None] = []
        harbor_ora_rewards: list[float | None] = []
        harbor_manifest_path: str | None = None

        if run_final_harbor:
            if progress_callback:
                progress_callback(
                    f"[harbor] Running final Harbor validation (repeats={harbor_repeats})..."
                )
            h_report = self.harbor_runner.validate_task(
                resolved_task,
                repeats=harbor_repeats,
                delete_env=True,
                timeout_sec=900.0,
                progress_callback=progress_callback,
            )
            harbor_validated = True
            harbor_passed = h_report.overall_passed
            harbor_nop_rewards = [t.reward for t in h_report.nop_trials]
            harbor_ora_rewards = [t.reward for t in h_report.oracle_trials]
            harbor_manifest_path = h_report.manifest_path

        duration_sec = round(time.monotonic() - t0, 3)
        delta = round(best_mut.mutation_score_strict - initial_mut.mutation_score_strict, 4)
        target_reached = best_mut.mutation_score_strict >= target_score
        summary = (
            f"Mutation score {initial_mut.mutation_score_strict:.2%} -> "
            f"{best_mut.mutation_score_strict:.2%} (delta={delta:+.2%}, "
            f"target>={target_score:.0%} {'REACHED' if target_reached else 'NOT REACHED'}, "
            f"killed={initial_mut.killed}->{best_mut.killed}, "
            f"survived={initial_mut.survived}->{best_mut.survived}, "
            f"harbor_passed={harbor_passed}) in {duration_sec:.2f}s"
        )

        report = TestImprovementReport(
            run_id=effective_run_id,
            task_slug=slug,
            task_dir=str(resolved_task),
            base_commit=base_commit,
            target_score=target_score,
            max_iterations=max_iterations,
            target_reached=target_reached,
            tests_modified=tests_modified,
            initial_mutation_score=initial_mut.mutation_score_strict,
            final_mutation_score=best_mut.mutation_score_strict,
            score_delta=delta,
            initial_killed=initial_mut.killed,
            final_killed=best_mut.killed,
            initial_survived=initial_mut.survived,
            final_survived=best_mut.survived,
            initial_suspected_equivalent=initial_mut.suspected_equivalent,
            final_suspected_equivalent=best_mut.suspected_equivalent,
            initial_mutation_report_path=initial_mut.report_path,
            final_mutation_report_path=best_mut.report_path,
            harbor_validated=harbor_validated,
            harbor_passed=harbor_passed,
            harbor_nop_rewards=harbor_nop_rewards,
            harbor_oracle_rewards=harbor_ora_rewards,
            harbor_manifest_path=harbor_manifest_path,
            lint_findings=lint_findings,
            total_usage=total_usage,
            duration_sec=duration_sec,
            iterations=iterations,
            remaining_weaknesses=best_mut.weaknesses,
            evidence_dir=str(ev_dir),
            report_path=str(report_file),
            test_diff_path=str(diff_file),
            summary=summary,
        )
        report_file.write_text(report.model_dump_json(indent=2), encoding="utf-8")
        return report
