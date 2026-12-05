"""Unit tests for cross-task replay, patch disjointness, quality reports, and export."""

from __future__ import annotations

import json
import subprocess
import zipfile
from pathlib import Path

from reposmith.config import DEFAULT_UPSTREAM_URL
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config
from reposmith.pipeline.benchmark import (
    build_benchmark_quality_report,
    export_benchmark,
    replay_benchmark,
)
from reposmith.pipeline.diversity import check_patch_disjointness


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _write_min_task(task_dir: Path, slug: str, base_sha: str, patch_text: str, instr: str) -> None:
    (task_dir / "environment").mkdir(parents=True, exist_ok=True)
    (task_dir / "solution").mkdir(exist_ok=True)
    (task_dir / "tests").mkdir(exist_ok=True)
    cfg = build_task_config(
        TaskTomlSpec(
            org="reposmith",
            slug=slug,
            description=instr,
            base_commit=base_sha,
            repository_url=DEFAULT_UPSTREAM_URL,
        )
    )
    (task_dir / "task.toml").write_text(cfg.model_dump_toml(), encoding="utf-8", newline="\n")
    (task_dir / "instruction.md").write_text(instr + "\n", encoding="utf-8", newline="\n")
    (task_dir / "environment" / "Dockerfile").write_text(
        f"FROM python:3.13-slim@sha256:{'0' * 64}\nUSER reposmith\n",
        encoding="utf-8",
        newline="\n",
    )
    (task_dir / "solution" / "solve.sh").write_text("#!/bin/bash\nset -e\n", encoding="utf-8")
    (task_dir / "solution" / "solution.patch").write_text(
        patch_text, encoding="utf-8", newline="\n"
    )
    (task_dir / "tests" / "test.sh").write_text(
        "#!/bin/bash\nmkdir -p /logs/verifier\necho 1 > /logs/verifier/reward.txt\n",
        encoding="utf-8",
        newline="\n",
    )
    (task_dir / "tests" / f"test_feature_{slug.replace('-', '_')}.py").write_text(
        "def test_ok() -> None:\n    assert True\n", encoding="utf-8", newline="\n"
    )
    (task_dir / "tests" / "fail_to_pass.json").write_text(
        json.dumps([f"tests/test_feature_{slug.replace('-', '_')}.py::test_ok"]) + "\n",
        encoding="utf-8",
    )
    (task_dir / "tests" / "pass_to_pass.json").write_text("[]\n", encoding="utf-8")


def test_patch_disjointness_detects_overlap() -> None:
    p1 = (
        "diff --git a/src/a.py b/src/a.py\n"
        "--- a/src/a.py\n"
        "+++ b/src/a.py\n"
        "@@ -10,4 +10,5 @@\n"
        "+    x = 1\n"
    )
    p2_other = (
        "diff --git a/src/b.py b/src/b.py\n"
        "--- a/src/b.py\n"
        "+++ b/src/b.py\n"
        "@@ -10,4 +10,5 @@\n"
        "+    y = 2\n"
    )
    p3_conflict = (
        "diff --git a/src/a.py b/src/a.py\n"
        "--- a/src/a.py\n"
        "+++ b/src/a.py\n"
        "@@ -12,4 +12,5 @@\n"
        "+    z = 3\n"
    )
    ok_res = check_patch_disjointness({"t1": p1, "t2": p2_other})
    assert ok_res.is_disjoint is True
    bad_res = check_patch_disjointness({"t1": p1, "t3": p3_conflict})
    assert bad_res.is_disjoint is False
    assert bad_res.overlapping_hunks


def test_replay_report_and_export_verification(tmp_path: Path) -> None:
    ws_root = tmp_path / "workspaces"
    repo_dir = ws_root / "click"
    (repo_dir / "src" / "pkg").mkdir(parents=True)
    (repo_dir / "pyproject.toml").write_text("[project]\nname='pkg'\n", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "mod_a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "mod_b.py").write_text("def b():\n    return 2\n", encoding="utf-8")
    _git(repo_dir, "init")
    _git(repo_dir, "config", "user.email", "t@example.com")
    _git(repo_dir, "config", "user.name", "Test")
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "base")
    base_sha = _git(repo_dir, "rev-parse", "HEAD")

    (repo_dir / "src" / "pkg" / "mod_a.py").write_text(
        "def a():\n    return 10\n", encoding="utf-8"
    )
    patch_a = _git(repo_dir, "diff", "--", "src/pkg/mod_a.py") + "\n"
    _git(repo_dir, "checkout", "--", ".")

    (repo_dir / "src" / "pkg" / "mod_b.py").write_text(
        "def b():\n    return 20\n", encoding="utf-8"
    )
    patch_b = _git(repo_dir, "diff", "--", "src/pkg/mod_b.py") + "\n"
    _git(repo_dir, "checkout", "--", ".")

    tasks_dir = tmp_path / "outputs" / "tasks"
    _write_min_task(tasks_dir / "task-alpha", "task-alpha", base_sha, patch_a, "Extend mod_a")
    _write_min_task(tasks_dir / "task-beta", "task-beta", base_sha, patch_b, "Extend mod_b")

    ev_root = tmp_path / "outputs" / "evidence"
    runs_dir = tmp_path / "outputs" / "runs"

    replay_rep = replay_benchmark(
        tasks_dir,
        evidence_root=ev_root,
        workspaces_root=ws_root,
        expected_base_commit=base_sha,
        run_harbor=False,
    )
    assert replay_rep.overall_passed is True
    assert replay_rep.task_count == 2
    assert replay_rep.patch_disjointness.is_disjoint is True

    qrep = build_benchmark_quality_report(
        tasks_dir,
        evidence_root=ev_root,
        runs_dir=runs_dir,
        out_dir=ev_root / "benchmark",
    )
    assert qrep.total_tasks == 2
    assert len(qrep.distinct_target_files) == 2
    assert Path(qrep.json_path).is_file()
    assert Path(qrep.markdown_path).is_file()

    exp_dir = tmp_path / "outputs" / "export"
    exp = export_benchmark(
        tasks_dir,
        export_dir=exp_dir,
        evidence_root=ev_root,
        runs_dir=runs_dir,
        workspaces_root=ws_root,
        verify_exported=True,
        verify_harbor_replay=False,
        create_archive=True,
        expected_base_commit=base_sha,
    )
    assert exp.export_verification_passed is True
    assert Path(exp.manifest_path).is_file()
    assert Path(exp.quality_report_json).is_file()
    assert Path(exp.quality_report_md).is_file()
    assert Path(exp.replay_guide_path).is_file()
    assert exp.archive_path is not None and Path(exp.archive_path).is_file()
    with zipfile.ZipFile(exp.archive_path, "r") as zf:
        names = set(zf.namelist())
        assert "benchmark_manifest.json" in names
        assert "benchmark_quality_report.json" in names
        assert "tasks/task-alpha/task.toml" in names
        assert "tasks/task-beta/instruction.md" in names
