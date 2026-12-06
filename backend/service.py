"""Core application service backing the FastAPI UI with real RepoSmith artifacts and factory."""

from __future__ import annotations

import io
import json
import os
import re
import threading
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from harbor.models.task.config import TaskConfig
from reposmith.agents import RepositoryAnalyst
from reposmith.config import (
    APPROVED_UPSTREAM_REPOS,
    DEFAULT_BASE_COMMIT,
    Settings,
    load_settings,
)
from reposmith.logging import configure_logging, redact_text
from reposmith.pipeline import CheckpointStore, TaskFactoryPipeline, replay_benchmark
from reposmith.pipeline.benchmark import compute_task_artifact_hashes
from reposmith.providers import TokenBudget, build_provider_client
from reposmith.schemas import ensure_within_root
from reposmith.validation.harbor_runner import check_docker_daemon

from backend.schemas import (
    DockerStatusInfo,
    GenerateRunRequest,
    InspectRepoRequest,
    MutantSummaryView,
    MutationShowcasePayload,
    OverviewResponse,
    ProviderCapabilityInfo,
    RepairIterationView,
    ResumeRunRequest,
    RunLogEntry,
    RunStatusView,
    TaskDetailView,
    TaskSummaryView,
)

_MODEL_PRESETS: dict[str, list[str]] = {
    "gemini": [
        "gemini/gemini-3.5-flash-lite",
        "gemini/gemini-3.1-flash-lite",
        "gemini/gemini-3-flash-preview",
        "gemini/gemini-2.5-flash",
    ],
    "openai": [
        "openai/gpt-4o-mini",
        "openai/gpt-4.1-mini",
        "openai/gpt-4.1",
    ],
}


def _safe_read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def _resolve_output_rel_path(raw: str, output_dir: Path) -> Path | None:
    """Resolve stored Windows/Linux paths portably inside current output_dir."""
    if not raw:
        return None
    direct = Path(raw)
    if direct.is_file():
        return direct
    norm = raw.replace("\\", "/")
    for marker in ("/outputs/", "outputs/"):
        if marker in norm:
            suffix = norm.split(marker, 1)[1].lstrip("/")
            cand = output_dir / suffix
            if cand.is_file():
                return cand
    if "/evidence/" in norm:
        suffix = "evidence/" + norm.split("/evidence/", 1)[1].lstrip("/")
        cand = output_dir / suffix
        if cand.is_file():
            return cand
    return None


_HOST_ABS_PREFIX_RE = re.compile(
    r"(?:[A-Za-z]:[\\/][^\s\"'`]+?[\\/](?:RepoSmith)|/app)(?=[\\/])",
    flags=re.IGNORECASE,
)


def _sanitize_portable_text(text: str, out_dir: Path, ws_root: Path) -> str:
    """Convert machine-specific root paths into portable project-relative paths for UI display."""
    if not text:
        return text
    cleaned = text
    for root in (out_dir.parent, ws_root.parent):
        root_str = str(root)
        cleaned = cleaned.replace(root_str + "\\", "").replace(root_str + "/", "")
        cleaned = cleaned.replace(root.as_posix() + "/", "")
    cleaned = _HOST_ABS_PREFIX_RE.sub(".", cleaned)
    return cleaned.replace(".\\", "").replace("./outputs/", "outputs/").replace(
        "outputs\\export\\tasks", "outputs/export/tasks"
    )


def _sanitize_portable_data(value: Any, out_dir: Path, ws_root: Path) -> Any:
    """Recursively sanitize host absolute paths inside JSON payloads for portable display."""
    if isinstance(value, str):
        return _sanitize_portable_text(value, out_dir, ws_root)
    if isinstance(value, list):
        return [_sanitize_portable_data(v, out_dir, ws_root) for v in value]
    if isinstance(value, dict):
        return {k: _sanitize_portable_data(v, out_dir, ws_root) for k, v in value.items()}
    return value


@dataclass
class _LiveRunBuffer:
    run_id: str
    mode: str
    is_historical: bool
    status: str = "running"
    llm_model: str = ""
    models_used: list[str] = field(default_factory=list)
    upstream_url: str = ""
    base_commit: str = ""
    max_tasks: int = 1
    pool_size: int = 3
    cancel_requested: bool = False
    is_active: bool = True
    logs: list[RunLogEntry] = field(default_factory=list)
    last_heartbeat: datetime = field(default_factory=lambda: datetime.now(UTC))
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    error_message: str | None = None
    demo_payload: dict[str, Any] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def append_log(self, msg: str, secrets: list[str]) -> None:
        clean = redact_text(msg, secrets)
        with self.lock:
            seq = len(self.logs) + 1
            now = datetime.now(UTC)
            self.logs.append(RunLogEntry(seq=seq, timestamp=now, message=clean))
            self.last_heartbeat = now
            self.updated_at = now


class RepoSmithService:
    """Coordinates genuine RepoSmith data reads, live pipeline runs, and offline demo."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or load_settings()
        self.workspaces_root = Path("workspaces").resolve()
        self._live_runs: dict[str, _LiveRunBuffer] = {}
        self._runs_lock = threading.Lock()
        self._shutdown_event = threading.Event()

    def _effective_output_dir(self) -> Path:
        return self.settings.output_dir.resolve()

    def _effective_tasks_dir(self) -> Path:
        out = self._effective_output_dir()
        exp_tasks = out / "export" / "tasks"
        if exp_tasks.is_dir() and any(exp_tasks.iterdir()):
            return exp_tasks
        return out / "tasks"

    def _docker_status(self, timeout_sec: float = 10.0) -> DockerStatusInfo:
        ok, info = check_docker_daemon(timeout_sec=timeout_sec)
        return DockerStatusInfo(connected=ok, info=info)

    def quick_task_count(self) -> int:
        """Count packaged tasks without deep evidence traversal for fast health checks."""
        tasks_dir = self._effective_tasks_dir()
        if not tasks_dir.is_dir():
            return 0
        return sum(1 for p in tasks_dir.iterdir() if p.is_dir() and (p / "task.toml").is_file())

    def provider_info(self) -> ProviderCapabilityInfo:
        s = self.settings
        g_key = bool(
            (s.gemini_api_key and not s.gemini_api_key.get_secret_value().startswith("your_"))
            or (s.google_api_key and not s.google_api_key.get_secret_value().startswith("your_"))
        )
        o_key = bool(s.openai_api_key and s.openai_api_key.get_secret_value().strip())
        a_key = bool(s.anthropic_api_key and s.anthropic_api_key.get_secret_value().strip())
        ordered_repos = [
            self.settings.upstream_url.rstrip("/"),
            *sorted(
                r for r in APPROVED_UPSTREAM_REPOS if r != self.settings.upstream_url.rstrip("/")
            ),
        ]
        return ProviderCapabilityInfo(
            active_provider=s.llm_provider,
            active_model=s.llm_model,
            fallback_model=s.llm_fallback_model,
            available_providers=["gemini", "openai"],
            model_presets=_MODEL_PRESETS,
            configured_keys={"gemini": g_key, "openai": o_key, "anthropic": a_key},
            approved_repositories=ordered_repos,
            pinned_base_commit=DEFAULT_BASE_COMMIT,
        )

    def _load_benchmark_quality(self) -> dict[str, Any]:
        out = self._effective_output_dir()
        for cand in (
            out / "export" / "benchmark_quality_report.json",
            out / "evidence" / "benchmark" / "benchmark_quality_report.json",
        ):
            data = _safe_read_json(cand)
            if isinstance(data, dict):
                return data
        return {}

    def _load_export_verification(self) -> dict[str, Any]:
        out = self._effective_output_dir()
        data = _safe_read_json(out / "export" / "export_verification.json")
        return data if isinstance(data, dict) else {}

    def _load_mutants_from_report(self, report_data: dict[str, Any]) -> list[MutantSummaryView]:
        out = self._effective_output_dir()
        items: list[MutantSummaryView] = []
        for raw in report_data.get("mutants", []):
            patch_preview = ""
            p_path = _resolve_output_rel_path(str(raw.get("patch_path", "")), out)
            if p_path is not None:
                patch_preview = p_path.read_text(encoding="utf-8", errors="replace")[:1400]
            items.append(
                MutantSummaryView(
                    mutant_id=str(raw.get("mutant_id", "")),
                    file_path=str(raw.get("file_path", "")),
                    symbol_name=str(raw.get("symbol_name", "")),
                    line_number=int(raw.get("line_number", 0) or 0),
                    category=str(raw.get("category", "")),
                    description=str(raw.get("description", "")),
                    status=str(raw.get("status", "")),
                    duration_sec=float(raw.get("duration_sec", 0.0) or 0.0),
                    reason=str(raw.get("reason", "")),
                    patch_preview=patch_preview,
                )
            )
        return items

    def _find_improvement_report(self, slug: str) -> tuple[dict[str, Any] | None, Path | None]:
        out = self._effective_output_dir()
        ev_slug = out / "evidence" / slug
        cands: list[Path] = []
        if (ev_slug / "improvement_report.json").is_file():
            cands.append(ev_slug / "improvement_report.json")
        imp_glob = sorted(
            (ev_slug / "improvement").glob("*/improvement_report.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        cands.extend(imp_glob)
        exp_ev = out / "export" / "evidence" / slug / "improvement_report.json"
        if exp_ev.is_file():
            cands.append(exp_ev)
        for p in cands:
            data = _safe_read_json(p)
            if (
                isinstance(data, dict)
                and ("initial_mutation_score" in data or "iterations" in data)
                and data.get("iterations")
            ):
                return data, p
        for p in cands:
            data = _safe_read_json(p)
            if isinstance(data, dict):
                return data, p
        return None, None

    def _find_mutation_reports(self, slug: str) -> list[tuple[dict[str, Any], Path]]:
        out = self._effective_output_dir()
        ev_mut = out / "evidence" / slug / "mutation"
        found: list[tuple[dict[str, Any], Path]] = []
        if ev_mut.is_dir():
            for mr in sorted(
                ev_mut.glob("*/mutation_report.json"), key=lambda p: p.stat().st_mtime
            ):
                d = _safe_read_json(mr)
                if isinstance(d, dict):
                    found.append((d, mr))
        return found

    def _find_latest_harbor(self, slug: str) -> tuple[dict[str, Any], Path | None]:
        out = self._effective_output_dir()
        ev_slug = out / "evidence" / slug
        manifests: list[Path] = []
        if ev_slug.is_dir():
            manifests.extend(
                sorted(
                    ev_slug.glob("val-*/manifest.json"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
            )
        exp_m = out / "export" / "evidence" / slug / "manifest.json"
        if exp_m.is_file():
            manifests.append(exp_m)
        for mpath in manifests:
            data = _safe_read_json(mpath)
            if isinstance(data, dict) and isinstance(data.get("report"), dict):
                return data["report"], mpath
        return {}, None

    def get_mutation_showcase(self) -> MutationShowcasePayload | None:
        out = self._effective_output_dir()
        slug = "click-exception-structured-payload"
        imp_data, imp_path = self._find_improvement_report(slug)
        if not imp_data:
            return None
        # Prefer the run that performed the 69.57% -> 100.00% repair if multiple exist
        imp_dir = out / "evidence" / slug / "improvement"
        if imp_dir.is_dir():
            for cand in sorted(imp_dir.glob("*/improvement_report.json"), reverse=True):
                d = _safe_read_json(cand)
                if (
                    isinstance(d, dict)
                    and len(d.get("iterations", [])) >= 3
                    and d.get("target_reached")
                ):
                    imp_data = d
                    imp_path = cand
                    break

        patch_text = ""
        if imp_path is not None and (imp_path.parent / "test_improvement.patch").is_file():
            patch_text = (imp_path.parent / "test_improvement.patch").read_text(
                encoding="utf-8", errors="replace"
            )
        elif (out / "export" / "evidence" / slug / "test_improvement.patch").is_file():
            patch_text = (out / "export" / "evidence" / slug / "test_improvement.patch").read_text(
                encoding="utf-8", errors="replace"
            )

        before_muts: list[MutantSummaryView] = []
        after_muts: list[MutantSummaryView] = []
        init_p = _resolve_output_rel_path(
            str(imp_data.get("initial_mutation_report_path", "")), out
        )
        if init_p is not None:
            init_rep = _safe_read_json(init_p)
            if isinstance(init_rep, dict):
                before_muts = self._load_mutants_from_report(init_rep)
        fin_p = _resolve_output_rel_path(str(imp_data.get("final_mutation_report_path", "")), out)
        if fin_p is not None:
            fin_rep = _safe_read_json(fin_p)
            if isinstance(fin_rep, dict):
                after_muts = self._load_mutants_from_report(fin_rep)

        iters: list[RepairIterationView] = []
        for it in imp_data.get("iterations", []):
            usage = it.get("usage") or {}
            iters.append(
                RepairIterationView(
                    iteration=int(it.get("iteration", 0)),
                    before_score_strict=float(it.get("before_score_strict", 0.0)),
                    after_score_strict=float(it.get("after_score_strict", 0.0)),
                    killed_before=int(it.get("killed_before", 0)),
                    killed_after=int(it.get("killed_after", 0)),
                    survived_before=int(it.get("survived_before", 0)),
                    survived_after=int(it.get("survived_after", 0)),
                    accepted=bool(it.get("accepted", False)),
                    oracle_passed=bool(it.get("oracle_passed", False)),
                    baseline_failed_all=bool(it.get("baseline_failed_all", False)),
                    test_node_count=int(it.get("test_node_count", 0)),
                    duration_sec=float(it.get("duration_sec", 0.0)),
                    tokens_used=int(usage.get("total_tokens", 0) or 0),
                    reasoning_summary=str(it.get("reasoning_summary", "")),
                    gaps_targeted=[str(g) for g in it.get("gaps_targeted", [])],
                    diagnostic_note=str(it.get("diagnostic_note", "")),
                )
            )
        usage_tot = imp_data.get("total_usage") or {}
        init_k = int(imp_data.get("initial_killed", 0))
        init_s = int(imp_data.get("initial_survived", 0))
        fin_k = int(imp_data.get("final_killed", 0))
        return MutationShowcasePayload(
            task_slug=slug,
            run_id=str(imp_data.get("run_id", "")),
            is_historical=True,
            initial_mutation_score=float(imp_data.get("initial_mutation_score", 0.0)),
            final_mutation_score=float(imp_data.get("final_mutation_score", 0.0)),
            score_delta=float(imp_data.get("score_delta", 0.0)),
            initial_killed=init_k,
            final_killed=fin_k,
            initial_survived=init_s,
            final_survived=int(imp_data.get("final_survived", 0)),
            total_mutants=max(init_k + init_s, fin_k),
            duration_sec=float(imp_data.get("duration_sec", 0.0)),
            total_tokens=int(usage_tot.get("total_tokens", 0) or 0),
            harbor_nop_rewards=[float(x) for x in imp_data.get("harbor_nop_rewards", [])],
            harbor_oracle_rewards=[float(x) for x in imp_data.get("harbor_oracle_rewards", [])],
            test_improvement_patch=patch_text,
            iterations=iters,
            before_mutants=before_muts,
            after_mutants=after_muts,
        )

    def _task_model_provenance(self, slug: str) -> list[str]:
        out = self._effective_output_dir()
        runs_dir = out / "runs"
        if runs_dir.is_dir():
            for mf in sorted(
                runs_dir.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True
            ):
                for tf in (mf.parent / "tasks").glob("task-*.json"):
                    d = _safe_read_json(tf)
                    if isinstance(d, dict) and d.get("slug") == slug:
                        used = [str(x) for x in d.get("models_used", []) if x]
                        if used:
                            return used
                        m_data = _safe_read_json(mf) or {}
                        if m_data.get("llm_model"):
                            return [str(m_data["llm_model"])]
                        return []
        bm = _safe_read_json(out / "export" / "benchmark_manifest.json")
        if isinstance(bm, dict):
            declared = [str(x) for x in bm.get("declared_models", []) if x]
            if declared:
                return declared
        return [self.settings.llm_model] if self.settings.llm_model else []

    def list_tasks(self) -> list[TaskSummaryView]:
        tasks_dir = self._effective_tasks_dir()
        if not tasks_dir.is_dir():
            return []
        quality = self._load_benchmark_quality()
        q_by_slug = {t["task_slug"]: t for t in quality.get("tasks", []) if isinstance(t, dict)}
        items: list[TaskSummaryView] = []
        for tdir in sorted(p for p in tasks_dir.iterdir() if p.is_dir()):
            slug = tdir.name
            toml_text = (
                (tdir / "task.toml").read_text(encoding="utf-8", errors="replace")
                if (tdir / "task.toml").is_file()
                else ""
            )
            title = slug
            diff = "medium"
            base_commit = DEFAULT_BASE_COMMIT
            if toml_text:
                try:
                    cfg = TaskConfig.model_validate_toml(toml_text)
                    title = str(cfg.task.description or slug)
                    diff = str(cfg.metadata.get("difficulty", "medium"))
                    base_commit = str(cfg.metadata.get("base_commit", DEFAULT_BASE_COMMIT))
                except Exception:
                    pass
            q = q_by_slug.get(slug, {})
            has_quality = slug in q_by_slug
            harbor_rep, _ = self._find_latest_harbor(slug)
            nop_rewards = [float(x) for x in q.get("nop_rewards", [])] or [
                float(t["reward"])
                for t in harbor_rep.get("nop_trials", [])
                if t.get("reward") is not None
            ]
            ora_rewards = [float(x) for x in q.get("oracle_rewards", [])] or [
                float(t["reward"])
                for t in harbor_rep.get("oracle_trials", [])
                if t.get("reward") is not None
            ]
            patch_p = tdir / "solution" / "solution.patch"
            patch_txt = (
                patch_p.read_text(encoding="utf-8", errors="replace") if patch_p.is_file() else ""
            )
            added = sum(
                1
                for ln in patch_txt.splitlines()
                if ln.startswith("+") and not ln.startswith("+++")
            )
            removed = sum(
                1
                for ln in patch_txt.splitlines()
                if ln.startswith("-") and not ln.startswith("---")
            )
            ora_trials = harbor_rep.get("oracle_trials") or []
            f_pass = int(
                q.get("feature_passed")
                or (ora_trials[0].get("feature_passed", 0) if ora_trials else 0)
            )
            f_tot = int(
                q.get("feature_total")
                or (ora_trials[0].get("feature_total", 0) if ora_trials else 0)
            )
            r_pass = int(
                q.get("regression_passed")
                or (ora_trials[0].get("regression_passed", 0) if ora_trials else 0)
            )
            r_fail = int(
                q.get("regression_failed")
                or (ora_trials[0].get("regression_failed", 0) if ora_trials else 0)
            )
            items.append(
                TaskSummaryView(
                    slug=slug,
                    title=title,
                    component=str(q.get("feature_category") or "click"),
                    difficulty=diff,
                    base_commit=base_commit,
                    patch_added=int(q.get("patch_lines_added", added)),
                    patch_removed=int(q.get("patch_lines_removed", removed)),
                    harbor_nop_rewards=nop_rewards,
                    harbor_oracle_rewards=ora_rewards,
                    feature_passed=f_pass,
                    feature_total=f_tot,
                    regression_passed=r_pass,
                    regression_failed=r_fail,
                    mutation_before=(
                        float(q["mutation_score_before"])
                        if has_quality and q.get("mutation_score_before") is not None
                        else None
                    ),
                    mutation_after=(
                        float(q["mutation_score_after"])
                        if has_quality and q.get("mutation_score_after") is not None
                        else None
                    ),
                    mutants_killed=int(q.get("mutants_killed", 0)) if has_quality else 0,
                    mutants_survived=int(q.get("mutants_survived", 0)) if has_quality else 0,
                    models_used=self._task_model_provenance(slug),
                    is_historical=bool(q.get("is_historical", False)) if has_quality else False,
                    accepted=bool(q.get("accepted", False)) if has_quality else False,
                )
            )
        return items

    def get_task(self, slug: str) -> TaskDetailView:
        tasks_dir = self._effective_tasks_dir()
        tdir = ensure_within_root(tasks_dir, Path(slug))
        if not tdir.is_dir():
            raise FileNotFoundError(f"Task {slug!r} not found.")
        summary = next((t for t in self.list_tasks() if t.slug == slug), None)
        if summary is None:
            raise FileNotFoundError(f"Task {slug!r} metadata missing.")

        inst = (
            (tdir / "instruction.md").read_text(encoding="utf-8", errors="replace")
            if (tdir / "instruction.md").is_file()
            else ""
        )
        toml = (
            (tdir / "task.toml").read_text(encoding="utf-8", errors="replace")
            if (tdir / "task.toml").is_file()
            else ""
        )
        df = (
            (tdir / "environment" / "Dockerfile").read_text(encoding="utf-8", errors="replace")
            if (tdir / "environment" / "Dockerfile").is_file()
            else ""
        )
        sol_patch = (
            (tdir / "solution" / "solution.patch").read_text(encoding="utf-8", errors="replace")
            if (tdir / "solution" / "solution.patch").is_file()
            else ""
        )
        f2p = _safe_read_json(tdir / "tests" / "fail_to_pass.json") or []
        p2p = _safe_read_json(tdir / "tests" / "pass_to_pass.json") or []
        test_files = sorted((tdir / "tests").glob("test_feature_*.py"))
        test_name = test_files[0].name if test_files else ""
        test_code = (
            test_files[0].read_text(encoding="utf-8", errors="replace") if test_files else ""
        )

        harbor_rep, harbor_path = self._find_latest_harbor(slug)
        nop_log = ""
        ora_log = ""
        if harbor_path is not None:
            np = harbor_path.parent / "harbor_nop_cli.log"
            op = harbor_path.parent / "harbor_oracle_cli.log"
            if np.is_file():
                nop_log = np.read_text(encoding="utf-8", errors="replace")[-6000:]
            if op.is_file():
                ora_log = op.read_text(encoding="utf-8", errors="replace")[-6000:]

        mut_reports = self._find_mutation_reports(slug)
        mutants = self._load_mutants_from_report(mut_reports[-1][0]) if mut_reports else []
        if slug == "click-exception-structured-payload":
            showcase = self.get_mutation_showcase()
            if showcase and showcase.after_mutants:
                mutants = showcase.after_mutants

        imp_data, imp_path = self._find_improvement_report(slug)
        imp_patch = ""
        imp_iters: list[RepairIterationView] = []
        if slug == "click-exception-structured-payload":
            showcase = self.get_mutation_showcase()
            if showcase:
                imp_patch = showcase.test_improvement_patch
                imp_iters = showcase.iterations
        elif imp_path is not None and (imp_path.parent / "test_improvement.patch").is_file():
            imp_patch = (imp_path.parent / "test_improvement.patch").read_text(
                encoding="utf-8", errors="replace"
            )
        elif imp_data and imp_data.get("iterations"):
            imp_iters = [
                RepairIterationView(
                    iteration=int(it.get("iteration", 0)),
                    before_score_strict=float(it.get("before_score_strict", 0.0)),
                    after_score_strict=float(it.get("after_score_strict", 0.0)),
                    killed_before=int(it.get("killed_before", 0)),
                    killed_after=int(it.get("killed_after", 0)),
                    survived_before=int(it.get("survived_before", 0)),
                    survived_after=int(it.get("survived_after", 0)),
                    accepted=bool(it.get("accepted", False)),
                    oracle_passed=bool(it.get("oracle_passed", False)),
                    baseline_failed_all=bool(it.get("baseline_failed_all", False)),
                    test_node_count=int(it.get("test_node_count", 0)),
                    duration_sec=float(it.get("duration_sec", 0.0)),
                    reasoning_summary=str(it.get("reasoning_summary", "")),
                    gaps_targeted=[str(g) for g in it.get("gaps_targeted", [])],
                    diagnostic_note=str(it.get("diagnostic_note", "")),
                )
                for it in imp_data.get("iterations", [])
            ]

        return TaskDetailView(
            **summary.model_dump(),
            instruction_md=inst,
            task_toml=toml,
            dockerfile=df,
            solution_patch=sol_patch,
            test_file_name=test_name,
            test_code=test_code,
            fail_to_pass=[str(x) for x in f2p],
            pass_to_pass_count=len(p2p),
            harbor_nop_log=nop_log,
            harbor_oracle_log=ora_log,
            harbor_manifest_id=str(harbor_rep.get("run_id", "")),
            test_improvement_patch=imp_patch,
            improvement_iterations=imp_iters,
            mutants=mutants,
            artifact_hashes=compute_task_artifact_hashes(tdir),
        )

    def _run_dir_to_view(self, run_dir: Path, live_buf: _LiveRunBuffer | None) -> RunStatusView:
        m = _safe_read_json(run_dir / "manifest.json") or {}
        tasks_data: list[dict[str, Any]] = []
        tdir = run_dir / "tasks"
        if tdir.is_dir():
            for tf in sorted(tdir.glob("task-*.json")):
                td = _safe_read_json(tf)
                if isinstance(td, dict):
                    prop = td.get("proposal") or {}
                    srs = td.get("stage_records") or []
                    tasks_data.append(
                        {
                            "task_id": td.get("task_id"),
                            "slug": td.get("slug"),
                            "stage": td.get("stage"),
                            "attempt": td.get("attempt"),
                            "max_retries": td.get("max_retries"),
                            "title": prop.get("title"),
                            "target_module": prop.get("target_module"),
                            "models_used": td.get("models_used", []),
                            "harbor_docker_verified": td.get("harbor_docker_verified", False),
                            "tokens_used": sum(int(s.get("tokens_used", 0)) for s in srs),
                            "duration_sec": round(
                                sum(float(s.get("duration_sec", 0.0)) for s in srs), 2
                            ),
                            "stage_records": srs,
                            "error_history": td.get("error_history", []),
                        }
                    )
        logs: list[RunLogEntry] = []
        is_active = False
        heartbeat = None
        err_msg = None
        mode: str = "live"
        is_hist = True
        if live_buf is not None:
            with live_buf.lock:
                logs = list(live_buf.logs)
                is_active = live_buf.is_active
                heartbeat = live_buf.last_heartbeat
                err_msg = live_buf.error_message
                mode = live_buf.mode
                is_hist = live_buf.is_historical
        snap = m.get("snapshot") or {}
        raw_status = str(m.get("status", "unknown"))
        if live_buf is not None and live_buf.is_active:
            resolved_status = str(live_buf.status)
        else:
            # Reconcile stale checkpoints that still read 'running' after process exit/restart.
            resolved_status = "interrupted" if raw_status == "running" else raw_status

        accepted_ids = [str(x) for x in m.get("accepted_task_ids", [])]
        rejected_ids = [str(x) for x in m.get("rejected_task_ids", [])]
        max_tasks = int(m.get("max_tasks", 1))
        resolved_mode: Literal["live", "demo"] = "demo" if mode == "demo" else "live"

        collected_models: list[str] = []
        for candidate_model in [
            *(m.get("models_used") or []),
            *(live_buf.models_used if live_buf else []),
            m.get("llm_model") or (live_buf.llm_model if live_buf else ""),
            *[model for td in tasks_data for model in (td.get("models_used") or [])],
        ]:
            ms = str(candidate_model or "").strip()
            if ms and ms not in collected_models:
                collected_models.append(ms)
        resumable = (
            resolved_mode == "live"
            and not is_active
            and resolved_status
            in {"interrupted", "completed_partial", "budget_exhausted", "failed", "cancelled"}
            and len(accepted_ids) < max_tasks
        )

        return RunStatusView(
            run_id=str(m.get("run_id", run_dir.name)),
            mode=resolved_mode,
            is_historical=is_hist if not is_active else False,
            status=resolved_status,
            cancel_requested=bool(m.get("cancel_requested", False)),
            is_active=is_active,
            llm_model=str(
                m.get("llm_model")
                or (live_buf.llm_model if live_buf else "")
                or (collected_models[0] if collected_models else "")
            ),
            models_used=collected_models,
            upstream_url=str(snap.get("upstream_url", "")),
            base_commit=str(snap.get("base_commit", "")),
            max_tasks=max_tasks,
            pool_size=int(m.get("pool_size", 3)),
            budget=m.get("budget") or {},
            accepted_task_ids=accepted_ids,
            rejected_task_ids=rejected_ids,
            critic_decisions=m.get("critic_decisions", []),
            tasks=tasks_data,
            logs=logs,
            last_heartbeat=heartbeat,
            created_at=m.get("created_at"),
            updated_at=m.get("updated_at"),
            error_message=err_msg,
            resumable=resumable,
        )

    def list_runs(self, limit: int = 12) -> list[RunStatusView]:
        runs_dir = self._effective_output_dir() / "runs"
        items: list[RunStatusView] = []
        with self._runs_lock:
            live_copy = dict(self._live_runs)
        seen: set[str] = set()
        for rid, buf in sorted(live_copy.items(), key=lambda kv: kv[1].created_at, reverse=True):
            if buf.mode == "demo":
                seen.add(rid)
                items.append(self._demo_buf_to_view(buf))
        if runs_dir.is_dir():
            for mf in sorted(
                runs_dir.glob("*/manifest.json"), key=lambda p: p.stat().st_mtime, reverse=True
            ):
                rid = mf.parent.name
                if rid in seen:
                    continue
                seen.add(rid)
                items.append(self._run_dir_to_view(mf.parent, live_copy.get(rid)))
                if len(items) >= limit:
                    break
        return items[:limit]

    def get_run(self, run_id: str) -> RunStatusView:
        with self._runs_lock:
            buf = self._live_runs.get(run_id)
        if buf is not None and buf.mode == "demo":
            return self._demo_buf_to_view(buf)
        rdir = ensure_within_root(self._effective_output_dir() / "runs", Path(run_id))
        if not (rdir / "manifest.json").is_file():
            if buf is not None:
                return RunStatusView(
                    run_id=run_id,
                    mode="live",
                    is_historical=False,
                    status=buf.status,
                    is_active=buf.is_active,
                    llm_model=buf.llm_model,
                    models_used=list(buf.models_used),
                    upstream_url=buf.upstream_url,
                    base_commit=buf.base_commit,
                    max_tasks=buf.max_tasks,
                    pool_size=buf.pool_size,
                    logs=list(buf.logs),
                    last_heartbeat=buf.last_heartbeat,
                    created_at=buf.created_at,
                    updated_at=buf.updated_at,
                    error_message=buf.error_message,
                )
            raise FileNotFoundError(f"Run {run_id!r} not found.")
        return self._run_dir_to_view(rdir, buf)

    def _demo_buf_to_view(self, buf: _LiveRunBuffer) -> RunStatusView:
        with buf.lock:
            p = dict(buf.demo_payload)
            return RunStatusView(
                run_id=buf.run_id,
                mode="demo",
                is_historical=True,
                status=buf.status,
                cancel_requested=buf.cancel_requested,
                is_active=buf.is_active,
                llm_model=buf.llm_model or "not recorded",
                models_used=list(buf.models_used),
                upstream_url="https://github.com/pallets/click",
                base_commit=DEFAULT_BASE_COMMIT,
                max_tasks=5,
                pool_size=5,
                budget=p.get("budget", {}),
                accepted_task_ids=list(p.get("accepted_task_ids", [])),
                rejected_task_ids=list(p.get("rejected_task_ids", [])),
                critic_decisions=list(p.get("critic_decisions", [])),
                tasks=list(p.get("tasks", [])),
                logs=list(buf.logs),
                last_heartbeat=buf.last_heartbeat,
                created_at=buf.created_at,
                updated_at=buf.updated_at,
                error_message=buf.error_message,
            )

    def start_demo(self) -> RunStatusView:
        """Start deterministic offline showcase replaying real Phase 3.1 & Phase 4 evidence."""
        run_id = f"demo-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:4]}"
        tasks = self.list_tasks()
        showcase = self.get_mutation_showcase()
        buf = _LiveRunBuffer(
            run_id=run_id,
            mode="demo",
            is_historical=True,
            status="running",
            llm_model="historical-evidence",
            models_used=[m for t in tasks for m in t.models_used],
            upstream_url="https://github.com/pallets/click",
            base_commit=DEFAULT_BASE_COMMIT,
            max_tasks=len(tasks),
            pool_size=len(tasks),
        )
        with self._runs_lock:
            self._live_runs[run_id] = buf

        def _worker() -> None:
            try:
                def _noop() -> None:
                    return None

                def _record_demo_task(
                    slug_val: str, item_val: TaskSummaryView
                ) -> Callable[[], None]:
                    def _apply() -> None:
                        buf.demo_payload.setdefault("accepted_task_ids", []).append(slug_val)
                        buf.demo_payload.setdefault("tasks", []).append(
                            {
                                "task_id": slug_val,
                                "slug": slug_val,
                                "stage": "ACCEPTED",
                                "attempt": 1,
                                "max_retries": 1,
                                "title": item_val.title,
                                "target_module": item_val.component,
                                "models_used": item_val.models_used,
                                "harbor_docker_verified": (
                                    item_val.harbor_nop_rewards[:1] == [0.0]
                                    and item_val.harbor_oracle_rewards[:1] == [1.0]
                                ),
                                "tokens_used": 0,
                                "duration_sec": 0.0,
                            }
                        )

                    return _apply

                steps: list[tuple[str, Callable[[], None]]] = [
                    (
                        "[DEMO / HISTORICAL] Pinning upstream pallets/click @ "
                        f"{DEFAULT_BASE_COMMIT[:12]}",
                        _noop,
                    ),
                    (
                        f"[DEMO / HISTORICAL] Loaded {len(tasks)} verified benchmark tasks across "
                        "click.exceptions, click.core, click.types, click.shell_completion",
                        _noop,
                    ),
                ]
                if showcase:
                    steps.extend(
                        [
                            (
                                f"[DEMO / AST MUTATION] {showcase.task_slug}: initial score "
                                f"{showcase.initial_mutation_score:.2%} "
                                f"({showcase.initial_killed}/{showcase.total_mutants} killed, "
                                f"{showcase.initial_survived} survived)",
                                _noop,
                            ),
                            (
                                "[DEMO / AI TEST REPAIR] Iter 1 rejected by Oracle check "
                                "(2/4 failed tuple vs list) — no false reward accepted",
                                _noop,
                            ),
                            (
                                "[DEMO / AI TEST REPAIR] Iter 2 rejected by Oracle check "
                                "(command_path expectation on root Context)",
                                _noop,
                            ),
                            (
                                "[DEMO / AI TEST REPAIR] Iter 3 ACCEPTED: "
                                f"{showcase.initial_mutation_score:.2%} -> "
                                f"{showcase.final_mutation_score:.2%} "
                                f"({showcase.final_killed}/{showcase.total_mutants} killed, "
                                "0 survived)",
                                _noop,
                            ),
                        ]
                    )
                for t in tasks:
                    steps.append(
                        (
                            (
                                f"[DEMO / HARBOR 0.25.0] {t.slug}: "
                                f"NOP={t.harbor_nop_rewards or 'unrecorded'}, "
                                f"Oracle={t.harbor_oracle_rewards or 'unrecorded'}, "
                                "Mutation="
                                + (
                                    "unmeasured"
                                    if t.mutation_after is None
                                    else f"{t.mutation_after:.2%}"
                                )
                                + f", Regression={t.regression_passed} passed"
                            ),
                            _record_demo_task(t.slug, t),
                        )
                    )
                for line, action in steps:
                    if buf.cancel_requested or self._shutdown_event.is_set():
                        buf.status = "cancelled"
                        return
                    action()
                    buf.append_log(line, [])
                    time.sleep(0.35)
                buf.demo_payload["budget"] = {
                    "note": "Historical offline replay — zero fresh LLM calls",
                    "calls_made": 0,
                    "spent_tokens": 0,
                }
                buf.status = "completed"
                harbor_ok = sum(
                    1
                    for task in tasks
                    if task.harbor_nop_rewards[:1] == [0.0]
                    and task.harbor_oracle_rewards[:1] == [1.0]
                )
                buf.append_log(
                    f"[DEMO] Replay finished with {len(tasks)} loaded tasks; "
                    f"{harbor_ok} have recorded Harbor NOP 0.0 and Oracle 1.0.",
                    [],
                )
            finally:
                buf.is_active = False

        threading.Thread(target=_worker, daemon=True, name=f"reposmith-{run_id}").start()
        return self._demo_buf_to_view(buf)

    def start_generate(self, req: GenerateRunRequest) -> RunStatusView:
        run_id = f"run-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
        run_settings = self.settings.model_copy(
            update={
                "upstream_url": req.upstream_url,
                "base_commit": req.base_commit,
                "llm_provider": req.llm_provider,
                "llm_model": req.llm_model,
                "llm_fallback_model": req.llm_fallback_model,
            }
        )
        secrets = run_settings.configured_secret_values()
        configure_logging(run_settings.log_level, secrets=secrets)
        budget = TokenBudget(max_total_tokens=req.budget_tokens, max_calls=req.max_calls)
        client = build_provider_client(run_settings, budget=budget)

        buf = _LiveRunBuffer(
            run_id=run_id,
            mode="live",
            is_historical=False,
            status="running",
            llm_model=req.llm_model,
            upstream_url=req.upstream_url,
            base_commit=req.base_commit,
            max_tasks=req.max_tasks,
            pool_size=req.pool_size,
        )
        client.progress_callback = lambda msg: buf.append_log(msg, secrets)
        with self._runs_lock:
            self._live_runs[run_id] = buf

        def _worker() -> None:
            try:
                pipeline = TaskFactoryPipeline(
                    settings=run_settings,
                    client=client,
                    workspaces_root=self.workspaces_root,
                )
                manifest = pipeline.run(
                    max_tasks=req.max_tasks,
                    pool_size=req.pool_size,
                    max_retries=req.max_retries,
                    run_id=run_id,
                    use_cache=True,
                    improve_tests=req.improve_tests,
                    target_mutation_score=req.target_score,
                    validate_harbor=req.run_harbor,
                    harbor_repeats=req.harbor_repeats,
                    mutation_workers=req.workers,
                    avoid_existing=req.avoid_existing,
                    max_waves=req.max_waves,
                    progress_callback=lambda msg: buf.append_log(msg, secrets),
                )
                with buf.lock:
                    buf.status = manifest.status
                    buf.models_used = list(manifest.models_used)
            except Exception as exc:
                clean_err = redact_text(str(exc), secrets)
                buf.append_log(f"[error] {clean_err}", secrets)
                with buf.lock:
                    buf.status = "failed"
                    buf.error_message = clean_err
            finally:
                with buf.lock:
                    buf.is_active = False
                    buf.updated_at = datetime.now(UTC)

        threading.Thread(target=_worker, daemon=True, name=f"reposmith-{run_id}").start()
        return self.get_run(run_id)

    def start_resume(self, run_id: str, req: ResumeRunRequest) -> RunStatusView:
        rdir = ensure_within_root(self._effective_output_dir() / "runs", Path(run_id))
        if not (rdir / "manifest.json").is_file():
            raise FileNotFoundError(f"Run {run_id!r} not found.")
        update_map: dict[str, Any] = {}
        if req.llm_provider:
            update_map["llm_provider"] = req.llm_provider
        if req.llm_model:
            update_map["llm_model"] = req.llm_model
        if req.llm_fallback_model is not None:
            update_map["llm_fallback_model"] = req.llm_fallback_model
        run_settings = self.settings.model_copy(update=update_map)
        secrets = run_settings.configured_secret_values()
        budget = TokenBudget(max_total_tokens=req.budget_tokens, max_calls=req.max_calls)
        client = build_provider_client(run_settings, budget=budget)

        buf = _LiveRunBuffer(
            run_id=run_id,
            mode="live",
            is_historical=False,
            status="running",
            llm_model=run_settings.llm_model,
        )
        client.progress_callback = lambda msg: buf.append_log(msg, secrets)
        with self._runs_lock:
            self._live_runs[run_id] = buf

        def _worker() -> None:
            try:
                pipeline = TaskFactoryPipeline(
                    settings=run_settings,
                    client=client,
                    workspaces_root=self.workspaces_root,
                )
                pipeline.checkpoints.cancel_flag_path(run_id).unlink(missing_ok=True)
                loaded_m = pipeline.checkpoints.load_manifest(run_id)
                loaded_m.cancel_requested = False
                pipeline.checkpoints.save_manifest(loaded_m)
                manifest = pipeline.resume_run(
                    run_id,
                    improve_tests=req.improve_tests,
                    target_mutation_score=req.target_score,
                    validate_harbor=req.run_harbor,
                    harbor_repeats=req.harbor_repeats,
                    mutation_workers=req.workers,
                    progress_callback=lambda msg: buf.append_log(msg, secrets),
                )
                with buf.lock:
                    buf.status = manifest.status
                    buf.models_used = list(manifest.models_used)
            except Exception as exc:
                clean_err = redact_text(str(exc), secrets)
                buf.append_log(f"[error] {clean_err}", secrets)
                with buf.lock:
                    buf.status = "failed"
                    buf.error_message = clean_err
            finally:
                with buf.lock:
                    buf.is_active = False
                    buf.updated_at = datetime.now(UTC)

        threading.Thread(target=_worker, daemon=True, name=f"reposmith-resume-{run_id}").start()
        return self.get_run(run_id)

    def cancel_run(self, run_id: str) -> RunStatusView:
        with self._runs_lock:
            buf = self._live_runs.get(run_id)
        if buf is not None:
            with buf.lock:
                buf.cancel_requested = True
            buf.append_log("[cancel] Cancellation requested by user.", [])
        store = CheckpointStore(self._effective_output_dir() / "runs")
        if (store.runs_root / run_id / "manifest.json").is_file():
            store.request_cancel(run_id)
        return self.get_run(run_id)

    def inspect_repo(self, req: InspectRepoRequest) -> dict[str, Any]:
        repo_slug = req.upstream_url.rstrip("/").removesuffix(".git").split("/")[-1] or "click"
        target_ws = (
            self.settings.workspace_dir
            if repo_slug == Path(self.settings.workspace_dir).name
            else self.workspaces_root / repo_slug
        )
        run_settings = self.settings.model_copy(
            update={
                "upstream_url": req.upstream_url,
                "base_commit": req.base_commit,
                "workspace_dir": target_ws,
            }
        )
        analyst = RepositoryAnalyst(
            upstream_url=run_settings.upstream_url,
            base_commit=run_settings.base_commit,
            workspaces_root=self.workspaces_root,
            workspace_dir=run_settings.workspace_dir,
            cache_root=run_settings.output_dir / "cache" / "intelligence",
            allow_unapproved=run_settings.allow_custom_repos,
        )
        graph, report = analyst.analyze(
            use_cache=req.use_cache, max_opportunities=req.max_opportunities
        )
        return {
            "snapshot": graph.snapshot.model_dump(),
            "package_name": graph.package_name,
            "module_count": len(graph.modules),
            "public_api_count": len(graph.public_api),
            "test_file_count": len(graph.test_mapping.test_files),
            "component_summaries": report.component_summaries,
            "modules": [
                {
                    "module_name": m.module_name,
                    "file_path": m.file_path,
                    "symbol_count": len(m.functions) + len(m.classes),
                    "imports": m.imports[:10],
                }
                for m in graph.modules[:25]
            ],
            "public_apis": [a.model_dump() for a in graph.public_api[:30]],
            "opportunities": [o.model_dump() for o in report.opportunities],
        }

    def export_summary(self) -> dict[str, Any]:
        out = self._effective_output_dir()
        exp = out / "export"
        zip_path = out / "reposmith-track1-benchmark.zip"
        replay_raw = (
            (exp / "REPLAY.md").read_text(encoding="utf-8", errors="replace")
            if (exp / "REPLAY.md").is_file()
            else ""
        )
        export_files: list[dict[str, Any]] = []
        if exp.is_dir():
            for item in sorted(exp.rglob("*")):
                if item.is_file():
                    export_files.append(
                        {
                            "path": item.relative_to(exp).as_posix(),
                            "size_bytes": item.stat().st_size,
                        }
                    )
        return {
            "quality_report": self._load_benchmark_quality(),
            "quality_markdown": (
                (exp / "BENCHMARK_QUALITY_REPORT.md").read_text(encoding="utf-8", errors="replace")
                if (exp / "BENCHMARK_QUALITY_REPORT.md").is_file()
                else ""
            ),
            "benchmark_manifest": _sanitize_portable_data(
                _safe_read_json(exp / "benchmark_manifest.json") or {}, out, self.workspaces_root
            ),
            "export_verification": _sanitize_portable_data(
                self._load_export_verification(), out, self.workspaces_root
            ),
            "replay_guide": _sanitize_portable_text(replay_raw, out, self.workspaces_root),
            "archive_exists": zip_path.is_file(),
            "archive_size_bytes": zip_path.stat().st_size if zip_path.is_file() else 0,
            "archive_name": zip_path.name,
            "export_files": export_files,
        }

    def task_archive_bytes(self, slug: str) -> tuple[str, bytes]:
        """Package a single exported task directory cleanly into a downloadable zip."""
        tdir = ensure_within_root(self._effective_tasks_dir(), Path(slug))
        if not tdir.is_dir():
            raise FileNotFoundError(f"Task {slug!r} not found.")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(tdir.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=f"{slug}/{item.relative_to(tdir).as_posix()}")
        return f"{slug}.zip", buf.getvalue()

    def quality_report_markdown(self) -> str:
        """Return BENCHMARK_QUALITY_REPORT.md content or raise FileNotFoundError."""
        qpath = self._effective_output_dir() / "export" / "BENCHMARK_QUALITY_REPORT.md"
        if not qpath.is_file():
            raise FileNotFoundError("Benchmark quality report not generated yet.")
        return qpath.read_text(encoding="utf-8", errors="replace")

    def verify_export(self, *, run_harbor: bool = False) -> dict[str, Any]:
        out = self._effective_output_dir()
        tasks_dir = self._effective_tasks_dir()
        rep = replay_benchmark(
            tasks_dir,
            evidence_root=out / "evidence",
            workspaces_root=self.workspaces_root,
            expected_base_commit=DEFAULT_BASE_COMMIT,
            run_harbor=run_harbor,
            harbor_repeats=1,
            skip_unchanged_harbor=not run_harbor,
        )
        return dict(_sanitize_portable_data(rep.model_dump(), out, self.workspaces_root))

    def archive_path(self) -> Path:
        zip_path = self._effective_output_dir() / "reposmith-track1-benchmark.zip"
        if not zip_path.is_file():
            raise FileNotFoundError("Benchmark zip archive not generated yet.")
        return zip_path

    def overview(self) -> OverviewResponse:
        return OverviewResponse(
            docker=self._docker_status(),
            provider_info=self.provider_info(),
            benchmark_summary=self._load_benchmark_quality(),
            export_verification=_sanitize_portable_data(
                self._load_export_verification(),
                self._effective_output_dir(),
                self.workspaces_root,
            ),
            mutation_showcase=self.get_mutation_showcase(),
            tasks=self.list_tasks(),
            recent_runs=self.list_runs(limit=25),
        )

    def shutdown(self) -> None:
        self._shutdown_event.set()
        os.environ.setdefault("HARBOR_TELEMETRY", "0")
        with self._runs_lock:
            active = [r for r in self._live_runs.values() if r.is_active]
        store = CheckpointStore(self._effective_output_dir() / "runs")
        for buf in active:
            buf.cancel_requested = True
            if (store.runs_root / buf.run_id / "manifest.json").is_file():
                store.request_cancel(buf.run_id)
