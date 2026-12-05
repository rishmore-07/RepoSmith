"""Unit and isolated integration tests for AdversarialTestRepairAgent and improvement loop."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from reposmith.agents.contracts import TestRepairDraft
from reposmith.agents.test_repair_agent import (
    analyze_mutation_gaps,
    summarize_public_patch_contract,
)
from reposmith.config import DEFAULT_UPSTREAM_URL
from reposmith.packaging.conventions import TaskTomlSpec, build_task_config
from reposmith.pipeline.test_improvement import TestImprovementPipeline
from reposmith.providers import ProviderClient, TokenBudget, TokenUsage
from reposmith.providers.models import LLMRequest
from reposmith.validation.mutation import MutantCategory, MutantRecord, MutantStatus, MutationReport


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def test_analyze_mutation_gaps_reads_surviving_patch(tmp_path: Path) -> None:
    p_file = tmp_path / "mut-001.patch"
    p_file.write_text(
        "--- a/src/click/exceptions.py\n"
        "+++ b/src/click/exceptions.py\n"
        "@@ -10,3 +10,1 @@\n"
        "-        if self.param_hint is not None:\n"
        "-            data['param_hint'] = list(self.param_hint) "
        "if not isinstance(self.param_hint, str) else self.param_hint\n"
        "+        pass\n",
        encoding="utf-8",
    )
    rep = MutationReport(
        run_id="mut-1",
        task_slug="demo",
        task_dir=str(tmp_path),
        base_commit="a" * 40,
        oracle_baseline_passed=True,
        total_mutants=2,
        killed=1,
        survived=1,
        mutants=[
            MutantRecord(
                mutant_id="mut-001",
                file_path="src/click/exceptions.py",
                symbol_name="BadParameter.to_dict",
                line_number=164,
                category=MutantCategory.MISSING_LOGIC,
                description="Omit Assign",
                status=MutantStatus.SURVIVED,
                patch_path=str(p_file),
            ),
            MutantRecord(
                mutant_id="mut-002",
                file_path="src/click/exceptions.py",
                symbol_name="ClickException.to_dict",
                line_number=50,
                category=MutantCategory.INCORRECT_RETURN,
                description="Replace return",
                status=MutantStatus.KILLED,
                patch_path=str(p_file),
            ),
        ],
    )
    gaps = analyze_mutation_gaps(rep)
    assert len(gaps) == 1
    assert gaps[0].mutant_id == "mut-001"
    assert "param_hint" in gaps[0].behavioral_gap
    assert "isinstance" in gaps[0].behavioral_gap or "sequence" in gaps[0].behavioral_gap
    schema_notes = summarize_public_patch_contract(
        "@@ -10,1 +10,3 @@ class Demo:\n"
        "+    def to_dict(self) -> dict:\n"
        "+        if self.param is not None:\n"
        "+            data['param_name'] = self.param.name\n"
    )
    assert "Demo.to_dict" in schema_notes
    assert "param_name" in schema_notes


def test_improvement_pipeline_lifts_mutation_score_with_bounded_repair(tmp_path: Path) -> None:
    ws_root = tmp_path / "workspaces"
    repo_dir = ws_root / "click"
    (repo_dir / "src" / "pkg").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)
    (repo_dir / "pyproject.toml").write_text("[project]\nname='pkg'\n", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "logic.py").write_text(
        "def build_payload(name: str) -> dict[str, object]:\n"
        "    return {'name': name}\n",
        encoding="utf-8",
        newline="\n",
    )
    _git(repo_dir, "init")
    _git(repo_dir, "config", "user.email", "test@example.com")
    _git(repo_dir, "config", "user.name", "Test")
    _git(repo_dir, "add", ".")
    _git(repo_dir, "commit", "-m", "base")
    base_sha = _git(repo_dir, "rev-parse", "HEAD")

    (repo_dir / "src" / "pkg" / "logic.py").write_text(
        "def build_payload(\n"
        "    name: str, tags: list[str] | None = None, code: int = 1\n"
        ") -> dict[str, object]:\n"
        "    data: dict[str, object] = {'name': name, 'code': code}\n"
        "    if tags is not None:\n"
        "        data['tags'] = list(tags)\n"
        "    return data\n",
        encoding="utf-8",
        newline="\n",
    )
    patch_text = _git(repo_dir, "diff", "--", "src/pkg/logic.py") + "\n"
    _git(repo_dir, "checkout", "--", ".")

    task_dir = tmp_path / "outputs" / "tasks" / "pkg-payload"
    (task_dir / "environment").mkdir(parents=True)
    (task_dir / "solution").mkdir()
    (task_dir / "tests").mkdir()
    cfg = build_task_config(
        TaskTomlSpec(
            org="reposmith",
            slug="pkg-payload",
            description="Payload builder",
            base_commit=base_sha,
            repository_url=DEFAULT_UPSTREAM_URL,
        )
    )
    (task_dir / "task.toml").write_text(cfg.model_dump_toml(), encoding="utf-8", newline="\n")
    (task_dir / "instruction.md").write_text(
        "Extend `build_payload(name, tags=None, code=1)` to return `'name'`, `'code'`, "
        "and `'tags'` when `tags is not None`.\n",
        encoding="utf-8",
        newline="\n",
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        f"FROM python:3.13-slim@sha256:{'0' * 64}\nUSER reposmith\n",
        encoding="utf-8",
        newline="\n",
    )
    (task_dir / "solution" / "solve.sh").write_text("#!/bin/bash\n", encoding="utf-8", newline="\n")
    (task_dir / "solution" / "solution.patch").write_text(
        patch_text, encoding="utf-8", newline="\n"
    )
    (task_dir / "tests" / "test.sh").write_text(
        "#!/bin/bash\nexit 0\n", encoding="utf-8", newline="\n"
    )
    (task_dir / "tests" / "pass_to_pass.json").write_text("[]\n", encoding="utf-8", newline="\n")

    # Start with intentionally weak test ignoring `tags`
    (task_dir / "tests" / "test_feature_pkg_payload.py").write_text(
        "def test_basic_code() -> None:\n"
        "    from pkg.logic import build_payload\n"
        "    out = build_payload('x', code=2)\n"
        "    assert out['name'] == 'x'\n"
        "    assert out['code'] == 2\n",
        encoding="utf-8",
        newline="\n",
    )
    (task_dir / "tests" / "fail_to_pass.json").write_text(
        '["tests/test_feature_pkg_payload.py::test_basic_code"]\n',
        encoding="utf-8",
        newline="\n",
    )

    class _RepairStubProvider:
        provider_name = "stub"

        def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
            assert request.role == "adversarial_test_repair"
            strong_tests = (
                "def test_basic_code() -> None:\n"
                "    from pkg.logic import build_payload\n"
                "    assert build_payload('x') == {'name': 'x', 'code': 1}\n"
                "    out = build_payload('x', code=2)\n"
                "    assert out == {'name': 'x', 'code': 2}\n\n"
                "def test_tags_included_when_provided() -> None:\n"
                "    from pkg.logic import build_payload\n"
                "    out = build_payload('x', tags=['a', 'b'], code=3)\n"
                "    assert out == {'name': 'x', 'code': 3, 'tags': ['a', 'b']}\n"
                "    empty = build_payload('x', tags=[], code=1)\n"
                "    assert empty == {'name': 'x', 'code': 1, 'tags': []}\n"
            )
            payload = TestRepairDraft(
                reasoning_summary="Added exact dict equality and tags=list / tags=[] coverage.",
                target_gaps_addressed=["mut-001"],
                improved_test_code=strong_tests,
            )
            return payload.model_dump_json(), TokenUsage(
                prompt_tokens=100, completion_tokens=80, total_tokens=180
            )

    client = ProviderClient(
        provider=_RepairStubProvider(),
        model="stub-model",
        budget=TokenBudget(max_total_tokens=10_000),
    )
    pipeline = TestImprovementPipeline(
        client=client,
        evidence_root=tmp_path / "outputs" / "evidence",
        workspaces_root=ws_root,
    )
    report = pipeline.improve_task(
        task_dir,
        target_score=0.90,
        max_iterations=3,
        workers=2,
        max_mutants=20,
        run_final_harbor=False,
    )
    assert report.tests_modified is True
    assert report.final_mutation_score > report.initial_mutation_score
    assert report.final_killed > report.initial_killed
    assert report.target_reached is True
    assert Path(report.report_path).is_file()
    assert Path(report.test_diff_path).is_file()
    saved_f2p = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
    assert len(saved_f2p) == 2
