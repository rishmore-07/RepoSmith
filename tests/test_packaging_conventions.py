"""Tests validating Harbor 0.25.0 TaskConfig generation and `harbor lint` compliance."""

from __future__ import annotations

from pathlib import Path

from harbor.lint import lint_task
from harbor.models.task.config import TaskConfig
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config


def test_build_task_config_passes_harbor_lint(tmp_path: Path) -> None:
    task_dir = tmp_path / "click-sample-task"
    (task_dir / "environment").mkdir(parents=True)
    (task_dir / "solution").mkdir()
    (task_dir / "tests").mkdir()

    cfg = build_task_config(
        TaskTomlSpec(
            org="reposmith",
            slug="click-sample-task",
            description="Sample convention test task",
            base_commit=DEFAULT_BASE_COMMIT,
            repository_url=DEFAULT_UPSTREAM_URL,
        )
    )
    toml_text = cfg.model_dump_toml()
    (task_dir / "task.toml").write_text(toml_text, encoding="utf-8")

    # Round-trip through Harbor's TaskConfig parser
    reparsed = TaskConfig.model_validate_toml(toml_text)
    assert reparsed.metadata["base_commit"] == DEFAULT_BASE_COMMIT

    (task_dir / "instruction.md").write_text(
        "Add a sample option to Click commands.\n", encoding="utf-8"
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        f"FROM python:3.13-slim@sha256:{'0' * 64}\nWORKDIR /app\n", encoding="utf-8"
    )
    (task_dir / "solution" / "solve.sh").write_text(
        "#!/bin/bash\nset -e\necho ok\n", encoding="utf-8"
    )
    (task_dir / "tests" / "test.sh").write_text(
        "#!/bin/bash\nset -e\necho 1 > /logs/verifier/reward.txt\n", encoding="utf-8"
    )

    findings = lint_task(task_dir)
    assert findings == []
