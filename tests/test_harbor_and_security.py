"""Unit tests for Docker security guard and Harbor runner parsing/isolation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config
from reposmith.sandbox.docker_guard import validate_task_package_security
from reposmith.sandbox.subprocess_utils import subprocess_creationflags
from reposmith.validation.harbor_runner import (
    HarborRunner,
    _archive_harbor_logs,
    _parse_trial_dir,
    _sanitized_subprocess_env,
)


def _write_valid_task(task_dir: Path) -> None:
    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    (task_dir / "solution").mkdir(exist_ok=True)
    (task_dir / "tests").mkdir(exist_ok=True)
    cfg = build_task_config(
        TaskTomlSpec(
            org="reposmith",
            slug=task_dir.name,
            description="Sample task",
            base_commit=DEFAULT_BASE_COMMIT,
            repository_url=DEFAULT_UPSTREAM_URL,
        )
    )
    (task_dir / "task.toml").write_text(cfg.model_dump_toml(), encoding="utf-8")
    (task_dir / "instruction.md").write_text("Implement sample feature.\n", encoding="utf-8")
    (task_dir / "environment" / "Dockerfile").write_text(
        f"FROM python:3.13-slim@sha256:{'0' * 64}\nWORKDIR /app\nUSER reposmith\n",
        encoding="utf-8",
    )
    (task_dir / "solution" / "solve.sh").write_text("#!/bin/bash\nset -e\n", encoding="utf-8")
    (task_dir / "solution" / "solution.patch").write_text("diff --git\n", encoding="utf-8")
    (task_dir / "tests" / "test.sh").write_text(
        "#!/bin/bash\necho 1 > /logs/verifier/reward.txt\n", encoding="utf-8"
    )
    (task_dir / "tests" / "fail_to_pass.json").write_text('["t1"]\n', encoding="utf-8")
    (task_dir / "tests" / "pass_to_pass.json").write_text(
        '["tests/test_basic.py"]\n', encoding="utf-8"
    )


def test_docker_guard_accepts_compliant_and_rejects_violations(tmp_path: Path) -> None:
    good = tmp_path / "good-task"
    _write_valid_task(good)
    audit = validate_task_package_security(good)
    assert audit.passed is True
    assert audit.findings == []

    # Unpinned FROM, privileged flag, and runtime pip install in test.sh
    (good / "environment" / "Dockerfile").write_text(
        "FROM python:3.13-slim\nRUN echo --privileged\nCOPY tests/ /app/tests/\n",
        encoding="utf-8",
    )
    (good / "tests" / "test.sh").write_text("pip install pytest\n", encoding="utf-8")
    bad_audit = validate_task_package_security(good)
    assert bad_audit.passed is False
    assert any("sha256" in f for f in bad_audit.findings)
    assert any("privileged" in f for f in bad_audit.findings)
    assert any("tests/ or solution/" in f for f in bad_audit.findings)
    assert any("offline" in f for f in bad_audit.findings)


def test_sanitized_subprocess_env_strips_secrets_and_disables_telemetry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "secret-val")
    monkeypatch.setenv("MY_CUSTOM_TOKEN", "tok-val")
    monkeypatch.setenv("HARBOR_TELEMETRY", "1")
    monkeypatch.setenv("PATH", "/usr/bin")
    clean = _sanitized_subprocess_env()
    assert "GEMINI_API_KEY" not in clean
    assert "MY_CUSTOM_TOKEN" not in clean
    assert clean["HARBOR_TELEMETRY"] == "0"
    assert clean["PYTHONUTF8"] == "1"
    assert "PATH" in clean
    if sys.platform == "win32":
        assert subprocess_creationflags() != 0


def test_parse_trial_dir_reads_results_reward_and_ctrf(tmp_path: Path) -> None:
    trial = tmp_path / "trial-01"
    (trial / "verifier").mkdir(parents=True)
    (trial / "result.json").write_text(
        json.dumps(
            {
                "exception_info": None,
                "verifier_result": {"rewards": {"reward": 1.0}},
            }
        ),
        encoding="utf-8",
    )
    (trial / "verifier" / "reward.txt").write_text("1.0\n", encoding="utf-8")
    (trial / "verifier" / "ctrf_feature.json").write_text(
        json.dumps({"results": {"summary": {"passed": 4, "failed": 0, "other": 0}}}),
        encoding="utf-8",
    )
    (trial / "verifier" / "ctrf_regression.json").write_text(
        json.dumps({"results": {"summary": {"passed": 100, "failed": 0, "other": 0}}}),
        encoding="utf-8",
    )
    summary = _parse_trial_dir(trial, "oracle", 4)
    assert summary.reward == 1.0
    assert summary.feature_passed == 4
    assert summary.regression_passed == 100
    assert summary.exception_type is None


def test_harbor_runner_fails_closed_on_lint_and_security(tmp_path: Path) -> None:
    bad_task = tmp_path / "bad-task"
    _write_valid_task(bad_task)
    (bad_task / "environment" / "Dockerfile").write_text(
        "FROM python:latest\n", encoding="utf-8"
    )
    runner = HarborRunner(evidence_root=tmp_path / "evidence")
    report = runner.validate_task(bad_task, repeats=1)
    assert report.overall_passed is False
    assert report.security_findings
    assert Path(report.manifest_path).is_file()


def test_archive_harbor_logs_compacts_timestamp_and_handles_deep_paths(tmp_path: Path) -> None:
    src = tmp_path / "src"
    trial_dir = src / "2026-12-05__19-20-00" / ("t" * 40) / "verifier"
    trial_dir.mkdir(parents=True)
    (trial_dir / "reward.txt").write_text("1.0\n", encoding="utf-8")

    deep_dst = tmp_path / ("nested_" * 15) / "evidence" / "harbor_nop"
    _archive_harbor_logs(src, deep_dst)
    archived = deep_dst / ("t" * 40) / "verifier" / "reward.txt"
    assert archived.is_file() or (
        sys.platform == "win32"
        and Path(f"\\\\?\\{archived.resolve()}").is_file()
    )


def test_harbor_pass_timeout_terminates_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess as real_subprocess

    real_popen = real_subprocess.Popen

    def _sleeping_popen(
        cmd: list[str], **kwargs: object
    ) -> real_subprocess.Popen[str]:
        return real_popen(  # type: ignore[call-overload, no-any-return]
            [sys.executable, "-c", "import time; time.sleep(5)"], **kwargs
        )

    monkeypatch.setattr(real_subprocess, "Popen", _sleeping_popen)
    runner = HarborRunner(evidence_root=tmp_path / "evidence")
    streamed: list[str] = []
    rc, log_text, trials = runner._run_harbor_pass(
        harbor_exe=sys.executable,
        task_dir=tmp_path,
        agent_name="nop",
        repeats=1,
        out_dir=tmp_path / "out",
        delete_env=True,
        timeout_sec=0.3,
        feature_total=1,
        progress_callback=streamed.append,
    )
    assert rc == -1
    assert trials == []
    assert "timed out" in log_text.lower()
    assert any("Launching Harbor" in msg for msg in streamed)


@pytest.mark.docker
def test_harbor_docker_validates_click_candidate(tmp_path: Path) -> None:
    task_dir = (
        Path(__file__).resolve().parents[1]
        / "outputs"
        / "tasks"
        / "click-exception-structured-payload"
    )
    if not task_dir.is_dir():
        pytest.skip("Generated Click candidate package not present in outputs/tasks/")
    runner = HarborRunner(evidence_root=tmp_path / "evidence")
    report = runner.validate_task(task_dir, repeats=1, delete_env=True, timeout_sec=300)
    assert report.overall_passed is True
    assert report.lint_findings == []
    assert report.security_findings == []
    assert [t.reward for t in report.nop_trials] == [0.0]
    assert [t.reward for t in report.oracle_trials] == [1.0]
    assert report.nop_trials[0].feature_failed == 4
    assert report.oracle_trials[0].feature_passed == 4
    assert report.nop_trials[0].regression_failed == 0
    assert report.oracle_trials[0].regression_failed == 0
