"""Real Harbor 0.25.x subprocess execution, reward verification, and evidence archiving."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from harbor.lint import lint_task
from harbor.models.task.config import TaskConfig
from pydantic import BaseModel, Field

from reposmith.agents.contracts import FailureCategory
from reposmith.logging import redact_text
from reposmith.sandbox.docker_guard import validate_task_package_security
from reposmith.sandbox.subprocess_utils import (
    run_hidden,
    subprocess_creationflags,
    windows_safe_path,
)
from reposmith.schemas import ensure_within_root
from reposmith.validation.reward import parse_reward_text

_SECRET_ENV_SUBSTRINGS = ("API_KEY", "SECRET", "TOKEN", "PASSWORD", "CREDENTIAL")
_JOB_TS_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}__\d{2}-\d{2}-\d{2}$")


class HarborTrialSummary(BaseModel):
    """Structured result parsed from one actual Harbor trial directory."""

    trial_name: str
    agent_name: str
    exit_code: int | None = None
    reward: float | None = None
    exception_type: str | None = None
    exception_message: str | None = None
    feature_passed: int = 0
    feature_failed: int = 0
    feature_total: int = 0
    regression_passed: int = 0
    regression_failed: int = 0
    trial_dir: str
    reward_txt_path: str | None = None
    stdout_path: str | None = None


class HarborValidationReport(BaseModel):
    """Complete official Harbor NOP + Oracle validation report and evidence links."""

    run_id: str
    task_dir: str
    task_slug: str
    base_commit: str
    harbor_version: str
    repeats: int = Field(ge=1)
    lint_findings: list[str] = Field(default_factory=list)
    security_findings: list[str] = Field(default_factory=list)
    nop_trials: list[HarborTrialSummary] = Field(default_factory=list)
    oracle_trials: list[HarborTrialSummary] = Field(default_factory=list)
    nop_passed: bool = False
    oracle_passed: bool = False
    stability_passed: bool = False
    overall_passed: bool = False
    failure_category: FailureCategory = FailureCategory.NONE
    summary: str = ""
    evidence_dir: str = ""
    manifest_path: str = ""
    duration_sec: float = 0.0
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def _resolve_harbor_exe() -> str:
    found = shutil.which("harbor")
    if found is not None:
        return found
    venv_dir = Path(sys.executable).parent
    for suffix in ("", ".exe"):
        candidate = venv_dir / f"harbor{suffix}"
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError("Harbor CLI executable not found on PATH or inside active venv.")


def _sanitized_subprocess_env() -> dict[str, str]:
    """Strip model API keys and secrets and disable Harbor background telemetry."""
    clean = {
        k: v
        for k, v in os.environ.items()
        if not any(marker in k.upper() for marker in _SECRET_ENV_SUBSTRINGS)
    }
    clean["HARBOR_TELEMETRY"] = "0"
    clean.setdefault("PYTHONIOENCODING", "utf-8")
    clean.setdefault("PYTHONUTF8", "1")
    return clean


def check_docker_daemon(timeout_sec: float = 10.0) -> tuple[bool, str]:
    """Verify Docker daemon connectivity and Linux container backend before running Harbor."""
    if shutil.which("docker") is None:
        return False, "Docker CLI not found on PATH."
    try:
        proc = run_hidden(
            ["docker", "info", "--format", "{{.OSType}}|{{.Architecture}}|{{.ServerVersion}}"],
            env=_sanitized_subprocess_env(),
            timeout_sec=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return False, f"docker info timed out after {timeout_sec:.0f}s"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        return False, f"Docker daemon unreachable: {detail}"
    info = proc.stdout.strip()
    parts = info.split("|") if "|" in info else [info]
    os_type = parts[0].strip().lower()
    server_ver = parts[2].strip() if len(parts) >= 3 else ""
    if os_type != "linux" or (len(parts) >= 3 and not server_ver):
        detail = (proc.stderr or info).strip() or "daemon unreachable"
        return False, f"Docker daemon unreachable ({detail})"
    return True, info


def _read_ctrf_counts(path: Path) -> tuple[int, int]:
    if not path.is_file():
        return 0, 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        summary = data.get("results", {}).get("summary", {})
        passed = int(summary.get("passed", 0) or 0)
        failed = int(summary.get("failed", 0) or 0) + int(summary.get("other", 0) or 0)
        return passed, failed
    except (OSError, ValueError, TypeError):
        return 0, 0


def _parse_trial_dir(trial_dir: Path, agent_name: str, feature_total: int) -> HarborTrialSummary:
    results_json = trial_dir / "result.json"
    if not results_json.is_file():
        results_json = trial_dir / "results.json"
    verifier_dir = trial_dir / "verifier"
    reward_txt = verifier_dir / "reward.txt"
    stdout_txt = verifier_dir / "test-stdout.txt"

    reward: float | None = None
    exc_type: str | None = None
    exc_msg: str | None = None

    if results_json.is_file():
        try:
            data = json.loads(results_json.read_text(encoding="utf-8"))
            exc = data.get("exception_info")
            if isinstance(exc, dict):
                exc_type = str(exc.get("exception_type") or "TrialException")
                exc_msg = str(exc.get("exception_message") or "")
            ver_res = data.get("verifier_result")
            if isinstance(ver_res, dict) and isinstance(ver_res.get("rewards"), dict):
                raw_r = ver_res["rewards"].get("reward")
                if isinstance(raw_r, (int, float)):
                    reward = float(raw_r)
        except (OSError, ValueError, TypeError):
            exc_type = "TrialParseError"
            exc_msg = f"Failed to parse {results_json}"

    if reward is None and reward_txt.is_file():
        reward = parse_reward_text(reward_txt.read_text(encoding="utf-8", errors="ignore"))

    f_pass, f_fail = _read_ctrf_counts(verifier_dir / "ctrf_feature.json")
    r_pass, r_fail = _read_ctrf_counts(verifier_dir / "ctrf_regression.json")

    return HarborTrialSummary(
        trial_name=trial_dir.name,
        agent_name=agent_name,
        reward=reward,
        exception_type=exc_type,
        exception_message=exc_msg,
        feature_passed=f_pass,
        feature_failed=f_fail,
        feature_total=feature_total,
        regression_passed=r_pass,
        regression_failed=r_fail,
        trial_dir=str(trial_dir),
        reward_txt_path=str(reward_txt) if reward_txt.is_file() else None,
        stdout_path=str(stdout_txt) if stdout_txt.is_file() else None,
    )


def _find_trial_dirs(job_out_dir: Path) -> list[Path]:
    """Locate Harbor trial directories inside `<out_dir>/<job_name>/<trial_name>/`."""
    candidates: list[Path] = []
    if not job_out_dir.is_dir():
        return candidates
    seen: set[Path] = set()
    for filename in ("result.json", "results.json"):
        for results_file in sorted(job_out_dir.rglob(filename)):
            trial_dir = results_file.parent
            # Skip job-level result.json directly inside `<out_dir>/<job_name>/`
            if trial_dir.parent == job_out_dir or trial_dir == job_out_dir:
                continue
            if trial_dir not in seen:
                seen.add(trial_dir)
                candidates.append(trial_dir)
    return sorted(candidates)


def _archive_harbor_logs(src_root: Path, dst_root: Path) -> None:
    """Copy Harbor job/trial logs and verifier outputs without bulky trees or long Windows paths."""
    windows_safe_path(dst_root).mkdir(parents=True, exist_ok=True)
    for item in src_root.rglob("*"):
        rel = item.relative_to(src_root)
        if "artifacts" in rel.parts and rel.name != "manifest.json":
            continue
        # Strip Harbor's YYYY-MM-DD__HH-MM-SS job timestamp directory level to keep paths short.
        compact_parts = [p for p in rel.parts if not _JOB_TS_DIR_RE.match(p)]
        if not compact_parts:
            continue
        target = windows_safe_path(dst_root.joinpath(*compact_parts))
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(windows_safe_path(item), target)


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


class HarborRunner:
    """Executes actual Harbor CLI `nop` and `oracle` validations inside Docker."""

    def __init__(self, *, evidence_root: Path, secrets: list[str] | None = None) -> None:
        os.environ.setdefault("HARBOR_TELEMETRY", "0")
        self.evidence_root = evidence_root.resolve()
        self.evidence_root.mkdir(parents=True, exist_ok=True)
        self._secrets = secrets or []

    def _run_harbor_pass(
        self,
        *,
        harbor_exe: str,
        task_dir: Path,
        agent_name: str,
        repeats: int,
        out_dir: Path,
        delete_env: bool = True,
        keep_containers: bool = False,
        timeout_sec: float = 900.0,
        feature_total: int = 0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> tuple[int, str, list[HarborTrialSummary]]:
        out_dir.mkdir(parents=True, exist_ok=True)
        from reposmith.validation.harbor_static_isolation import harbor_cli_command

        cmd = harbor_cli_command(
            harbor_exe,
            [
                "run",
                "-p",
                str(task_dir),
                "-a",
                agent_name,
                "-k",
                str(repeats),
                "-o",
                str(out_dir),
                "--no-force-build",
                "--delete" if (delete_env and not keep_containers) else "--no-delete",
                "-y",
            ],
        )
        if keep_containers:
            cmd.extend(["--ek", "keep_containers=true"])
        if progress_callback is not None:
            progress_callback(
                f"[{agent_name}] Launching Harbor "
                f"(repeats={repeats}, timeout={timeout_sec:.0f}s)..."
            )

        lines: list[str] = []
        proc = subprocess.Popen(
            cmd,
            env=_sanitized_subprocess_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=subprocess_creationflags(),
        )

        def _consume_output() -> None:
            if proc.stdout is None:
                return
            try:
                for raw_line in proc.stdout:
                    line = raw_line.rstrip("\r\n")
                    lines.append(line)
                    if progress_callback is not None and line.strip():
                        clean = redact_text(line.strip(), self._secrets)
                        if clean:
                            progress_callback(f"[{agent_name}] {clean[:180]}")
            finally:
                proc.stdout.close()

        reader = threading.Thread(target=_consume_output, daemon=True)
        reader.start()

        timed_out = False
        cancelled = False
        try:
            rc = proc.wait(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.terminate()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
            rc = -1
        except KeyboardInterrupt:
            cancelled = True
            proc.terminate()
            try:
                proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5.0)
            reader.join(timeout=2.0)
            raise
        finally:
            if not cancelled:
                reader.join(timeout=5.0)

        if timed_out:
            timeout_note = (
                f"[{agent_name}] Harbor pass timed out after {timeout_sec:.0f}s "
                "and was terminated."
            )
            lines.append(timeout_note)
            if progress_callback is not None:
                progress_callback(timeout_note)

        raw_log = redact_text("\n".join(lines).strip(), self._secrets)
        trial_dirs = _find_trial_dirs(out_dir)
        trials = [_parse_trial_dir(td, agent_name, feature_total) for td in trial_dirs]
        return rc, raw_log, trials

    def validate_task(
        self,
        task_dir: Path,
        *,
        repeats: int = 1,
        delete_env: bool = True,
        keep_containers: bool = False,
        timeout_sec: float = 900.0,
        run_id: str | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> HarborValidationReport:
        """Run lint, security audit, and real Harbor `nop` + `oracle` passes."""
        start = time.monotonic()
        resolved_task = task_dir.resolve()
        slug = resolved_task.name
        effective_run_id = run_id or (
            f"val-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
        )

        evidence_dir = ensure_within_root(self.evidence_root, Path(slug) / effective_run_id)
        evidence_dir.mkdir(parents=True, exist_ok=True)

        lint_findings = [
            f"[{f.rule}] {f.path}: {f.message}" for f in lint_task(resolved_task)
        ]
        sec_audit = validate_task_package_security(resolved_task)

        base_commit = ""
        if (resolved_task / "task.toml").is_file():
            try:
                cfg = TaskConfig.model_validate_toml(
                    (resolved_task / "task.toml").read_text(encoding="utf-8")
                )
                base_commit = str(cfg.metadata.get("base_commit", ""))
            except Exception:
                base_commit = ""

        f2p_path = resolved_task / "tests" / "fail_to_pass.json"
        feature_total = (
            len(json.loads(f2p_path.read_text(encoding="utf-8")))
            if f2p_path.is_file()
            else 0
        )

        harbor_exe = _resolve_harbor_exe()
        ver_proc = run_hidden(
            [harbor_exe, "--version"],
            env=_sanitized_subprocess_env(),
            timeout_sec=15.0,
        )
        ver_lines = ver_proc.stdout.strip().splitlines()
        harbor_version = ver_lines[0] if ver_lines else "unknown"

        if lint_findings or not sec_audit.passed:
            report = HarborValidationReport(
                run_id=effective_run_id,
                task_dir=str(resolved_task),
                task_slug=slug,
                base_commit=base_commit,
                harbor_version=harbor_version,
                repeats=repeats,
                lint_findings=lint_findings,
                security_findings=sec_audit.findings,
                overall_passed=False,
                failure_category=FailureCategory.HARNESS_ERROR,
                summary=(
                    f"Pre-execution gate failed: {len(lint_findings)} lint finding(s), "
                    f"{len(sec_audit.findings)} security finding(s)."
                ),
                evidence_dir=str(evidence_dir),
                manifest_path=str(evidence_dir / "manifest.json"),
                duration_sec=round(time.monotonic() - start, 3),
            )
            windows_safe_path(evidence_dir / "manifest.json").write_text(
                report.model_dump_json(indent=2), encoding="utf-8"
            )
            return report

        docker_ok, docker_info = check_docker_daemon()
        if not docker_ok:
            report = HarborValidationReport(
                run_id=effective_run_id,
                task_dir=str(resolved_task),
                task_slug=slug,
                base_commit=base_commit,
                harbor_version=harbor_version,
                repeats=repeats,
                lint_findings=lint_findings,
                security_findings=sec_audit.findings,
                overall_passed=False,
                failure_category=FailureCategory.HARNESS_ERROR,
                summary=f"Docker preflight failed: {docker_info}",
                evidence_dir=str(evidence_dir),
                manifest_path=str(evidence_dir / "manifest.json"),
                duration_sec=round(time.monotonic() - start, 3),
            )
            windows_safe_path(evidence_dir / "manifest.json").write_text(
                report.model_dump_json(indent=2), encoding="utf-8"
            )
            return report
        if progress_callback is not None:
            progress_callback(f"[docker] Connected: {docker_info}")

        scratch_root = Path(tempfile.gettempdir()) / f"rs-h-{uuid4().hex[:8]}"
        nop_scratch = scratch_root / "nop"
        ora_scratch = scratch_root / "ora"
        nop_dir = evidence_dir / "harbor_nop"
        ora_dir = evidence_dir / "harbor_oracle"

        def _run_with_probe_retry(
            agent_name: str,
            scratch_dir: Path,
        ) -> tuple[int, str, list[HarborTrialSummary]]:
            rc, log, trials = self._run_harbor_pass(
                harbor_exe=harbor_exe,
                task_dir=resolved_task,
                agent_name=agent_name,
                repeats=repeats,
                out_dir=scratch_dir,
                delete_env=delete_env,
                keep_containers=keep_containers,
                timeout_sec=timeout_sec,
                feature_total=feature_total,
                progress_callback=progress_callback,
            )
            if not trials and "network_mode='no-network' is not supported by" in log:
                if progress_callback is not None:
                    progress_callback(
                        f"[{agent_name}] Retrying Harbor once after transient "
                        "egress-control kernel probe error..."
                    )
                shutil.rmtree(scratch_dir, ignore_errors=True)
                time.sleep(3.0)
                rc, log, trials = self._run_harbor_pass(
                    harbor_exe=harbor_exe,
                    task_dir=resolved_task,
                    agent_name=agent_name,
                    repeats=repeats,
                    out_dir=scratch_dir,
                    delete_env=delete_env,
                    keep_containers=keep_containers,
                    timeout_sec=timeout_sec,
                    feature_total=feature_total,
                    progress_callback=progress_callback,
                )
            return rc, log, trials

        try:
            nop_rc, nop_log, nop_trials = _run_with_probe_retry("nop", nop_scratch)
            _archive_harbor_logs(nop_scratch, nop_dir)
            windows_safe_path(evidence_dir / "harbor_nop_cli.log").write_text(
                nop_log, encoding="utf-8"
            )

            ora_rc, ora_log, ora_trials = _run_with_probe_retry("oracle", ora_scratch)
            _archive_harbor_logs(ora_scratch, ora_dir)
            windows_safe_path(evidence_dir / "harbor_oracle_cli.log").write_text(
                ora_log, encoding="utf-8"
            )
        finally:
            shutil.rmtree(scratch_root, ignore_errors=True)

        nop_ok = (
            nop_rc == 0
            and len(nop_trials) == repeats
            and all(
                t.exception_type is None
                and t.reward == 0.0
                and t.regression_failed == 0
                and t.feature_passed == 0
                and t.feature_failed >= 1
                for t in nop_trials
            )
        )
        ora_ok = (
            ora_rc == 0
            and len(ora_trials) == repeats
            and all(
                t.exception_type is None
                and t.reward == 1.0
                and t.regression_failed == 0
                and t.feature_failed == 0
                and t.feature_passed >= 1
                for t in ora_trials
            )
        )

        failure_cat = FailureCategory.NONE
        if not nop_ok:
            if (
                not nop_trials
                or any(t.exception_type is not None or t.reward is None for t in nop_trials)
            ):
                failure_cat = FailureCategory.HARNESS_ERROR
            elif any(t.regression_failed > 0 for t in nop_trials):
                failure_cat = FailureCategory.NOP_REGRESSION_FAIL
            else:
                failure_cat = FailureCategory.NOP_UNEXPECTED_PASS
        elif not ora_ok:
            if (
                not ora_trials
                or any(t.exception_type is not None or t.reward is None for t in ora_trials)
            ):
                failure_cat = FailureCategory.HARNESS_ERROR
            elif any(t.regression_failed > 0 for t in ora_trials):
                failure_cat = FailureCategory.ORACLE_REGRESSION_FAIL
            else:
                failure_cat = FailureCategory.ORACLE_FEATURE_FAIL

        overall = nop_ok and ora_ok
        summary = (
            f"Harbor {harbor_version} validation {'PASSED' if overall else 'FAILED'} "
            f"(repeats={repeats}): nop_rewards={[t.reward for t in nop_trials]}, "
            f"oracle_rewards={[t.reward for t in ora_trials]}"
        )

        report = HarborValidationReport(
            run_id=effective_run_id,
            task_dir=str(resolved_task),
            task_slug=slug,
            base_commit=base_commit,
            harbor_version=harbor_version,
            repeats=repeats,
            lint_findings=lint_findings,
            security_findings=sec_audit.findings,
            nop_trials=nop_trials,
            oracle_trials=ora_trials,
            nop_passed=nop_ok,
            oracle_passed=ora_ok,
            stability_passed=overall,
            overall_passed=overall,
            failure_category=failure_cat,
            summary=summary,
            evidence_dir=str(evidence_dir),
            manifest_path=str(evidence_dir / "manifest.json"),
            duration_sec=round(time.monotonic() - start, 3),
        )

        artifact_hashes = {
            "instruction.md": _hash_file(resolved_task / "instruction.md"),
            "task.toml": _hash_file(resolved_task / "task.toml"),
            "environment/Dockerfile": _hash_file(resolved_task / "environment" / "Dockerfile"),
            "solution/solution.patch": _hash_file(resolved_task / "solution" / "solution.patch"),
            "tests/test.sh": _hash_file(resolved_task / "tests" / "test.sh"),
            "tests/fail_to_pass.json": _hash_file(resolved_task / "tests" / "fail_to_pass.json"),
            "tests/pass_to_pass.json": _hash_file(resolved_task / "tests" / "pass_to_pass.json"),
        }
        payload = {
            "report": report.model_dump(mode="json"),
            "artifact_hashes": artifact_hashes,
        }
        windows_safe_path(evidence_dir / "manifest.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
        return report
