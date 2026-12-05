"""Unit and isolated integration tests for adversarial AST mutation testing."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from reposmith.config import DEFAULT_UPSTREAM_URL
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config
from reposmith.validation.mutation import (
    MutantCategory,
    MutantStatus,
    MutationRunner,
    generate_ast_mutants,
    parse_added_lines_from_patch,
)


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def test_parse_added_lines_from_patch() -> None:
    patch = (
        "diff --git a/src/mod.py b/src/mod.py\n"
        "--- a/src/mod.py\n"
        "+++ b/src/mod.py\n"
        "@@ -2,2 +2,4 @@ def f(x):\n"
        "     y = 1\n"
        "+    if x > 0:\n"
        "+        return {'ok': True}\n"
        "     return {}\n"
    )
    added = parse_added_lines_from_patch(patch)
    assert added == {"src/mod.py": {3, 4}}


def test_generate_ast_mutants_covers_all_categories_and_shadowing(tmp_path: Path) -> None:
    src = tmp_path / "src" / "demo.py"
    src.parent.mkdir(parents=True)
    code = (
        "class Widget:\n"
        "    def shadowed(self) -> int:\n"
        "        return 1\n"
        "\n"
        "    def shadowed(self) -> int:\n"
        "        return 1\n"
        "\n"
        "    def evaluate(self, count: int, flag: bool = False) -> dict[str, object]:\n"
        "        result = {'count': count}\n"
        "        if count >= 2 and not flag:\n"
        "            result['label'] = 'ok'\n"
        "        return result\n"
    )
    src.write_text(code, encoding="utf-8", newline="\n")
    patch = (
        "diff --git a/src/demo.py b/src/demo.py\n"
        "--- a/src/demo.py\n"
        "+++ b/src/demo.py\n"
        "@@ -1,0 +2,12 @@\n"
        + "".join(f"+{line}\n" for line in code.splitlines()[1:])
    )
    mutants = generate_ast_mutants(tmp_path, patch, max_mutants=40)
    cats = {m.category for m in mutants}
    assert MutantCategory.BOUNDARY_ERROR in cats
    assert MutantCategory.INCORRECT_CONDITION in cats
    assert MutantCategory.INCORRECT_RETURN in cats
    assert MutantCategory.MISSING_LOGIC in cats
    assert MutantCategory.INCOMPLETE_IMPLEMENTATION in cats

    shadowed = [m for m in mutants if m.line_number in (2, 3)]
    assert shadowed
    assert all(m.suspected_equivalent_reason is not None for m in shadowed)


def test_mutation_runner_classifies_killed_and_survived_with_weaknesses(tmp_path: Path) -> None:
    ws_root = tmp_path / "workspaces"
    repo_dir = ws_root / "click"
    (repo_dir / "src" / "pkg").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)
    (repo_dir / "pyproject.toml").write_text("[project]\nname='pkg'\n", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    orig_mod = (
        "def score_item(value: int, bonus: bool = False) -> dict[str, int]:\n"
        "    return {'base': value}\n"
    )
    (repo_dir / "src" / "pkg" / "logic.py").write_text(orig_mod, encoding="utf-8", newline="\n")

    _git(repo_dir, "init")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test")
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "base")
    base_sha = _git(repo_dir, "rev-parse", "HEAD")

    patched_mod = (
        "def score_item(value: int, bonus: bool = False) -> dict[str, int]:\n"
        "    payload = {'base': value}\n"
        "    if value > 0 and not bonus:\n"
        "        payload['extra'] = 10\n"
        "    return payload\n"
    )
    (repo_dir / "src" / "pkg" / "logic.py").write_text(patched_mod, encoding="utf-8", newline="\n")
    solution_patch = _git(repo_dir, "diff", "--", "src/pkg/logic.py") + "\n"
    _git(repo_dir, "checkout", "--", ".")

    task_dir = tmp_path / "task"
    (task_dir / "environment").mkdir(parents=True)
    (task_dir / "solution").mkdir()
    (task_dir / "tests").mkdir()
    cfg = build_task_config(
        TaskTomlSpec(
            org="reposmith",
            slug="task",
            description="Sample task",
            base_commit=base_sha,
            repository_url=DEFAULT_UPSTREAM_URL,
        )
    )
    (task_dir / "task.toml").write_text(cfg.model_dump_toml(), encoding="utf-8", newline="\n")
    (task_dir / "solution" / "solution.patch").write_text(
        solution_patch, encoding="utf-8", newline="\n"
    )
    # Intentionally weak test: verifies 'base' and value > 0, never tests bonus=True!
    (task_dir / "tests" / "test_feature_logic.py").write_text(
        "from pkg.logic import score_item\n\n"
        "def test_positive_only():\n"
        "    out = score_item(5, bonus=False)\n"
        "    assert out['base'] == 5\n"
        "    assert out['extra'] == 10\n",
        encoding="utf-8",
        newline="\n",
    )

    runner = MutationRunner(evidence_root=tmp_path / "evidence", workspaces_root=ws_root)
    report = runner.run_task_mutation(task_dir, workers=2, max_mutants=20, timeout_sec=15.0)
    assert report.oracle_baseline_passed is True
    assert report.total_mutants > 0
    assert report.killed > 0
    assert report.survived > 0
    assert any(m.status == MutantStatus.KILLED for m in report.mutants)
    assert any(m.status == MutantStatus.SURVIVED for m in report.mutants)
    assert 0.0 < report.mutation_score_killed_over_executed < 1.0
    assert len(report.weaknesses) == report.survived
    assert Path(report.report_path).is_file()
    persisted = json.loads(Path(report.report_path).read_text(encoding="utf-8"))
    assert persisted["killed"] == report.killed
    assert all(Path(m.patch_path).is_file() for m in report.mutants)
