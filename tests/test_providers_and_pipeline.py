"""Comprehensive unit tests for LLM providers, isolation, checkpoints, diversity, and retries."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel
from reposmith.agents.contracts import (
    ArchitectProposal,
    CodeEditOp,
    TestAuthorContext,
)
from reposmith.agents.solution_engineer import _extract_file_excerpt
from reposmith.agents.worktree_ops import (
    WorktreeOpError,
    apply_code_edits,
    parse_collected_node_ids,
    parse_pytest_counts,
)
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL, Settings
from reposmith.pipeline import (
    CheckpointStore,
    FactoryRunManifest,
    PipelineCancelledError,
    TaskFactoryPipeline,
    TaskRunCheckpoint,
    check_candidate_diversity,
)
from reposmith.providers import (
    BudgetExceededError,
    GeminiProvider,
    LLMCache,
    OpenAICompatibleProvider,
    ProviderClient,
    ProviderError,
    StructuredOutputError,
    TokenBudget,
    TokenUsage,
)
from reposmith.providers.models import LLMRequest
from reposmith.schemas import RepositorySnapshot, TaskLifecycleState, TaskSpec


class _SampleOut(BaseModel):
    value: int
    label: str


def test_gemini_provider_uses_header_and_redacts_errors() -> None:
    secret = "AIza" + "TestSecretKeyNeverAppearInErrors1234"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == secret
        assert secret not in str(request.url)
        return httpx.Response(
            403,
            text=f"Forbidden for key {secret}",
            request=request,
        )

    provider = GeminiProvider(api_key=secret, transport=httpx.MockTransport(handler))
    req = LLMRequest(
        role="test",
        model="gemini/gemini-2.5-flash",
        system_prompt="sys",
        user_prompt="usr",
        schema_name="_SampleOut",
    )
    with pytest.raises(ProviderError) as exc_info:
        provider.complete_json(req)
    assert secret not in str(exc_info.value)


def test_provider_client_retries_validation_caches_and_enforces_budget(tmp_path: Path) -> None:
    calls = 0

    class _FlakyProvider:
        provider_name = "mock"

        def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
            nonlocal calls
            calls += 1
            if calls == 1:
                return '{"value": "not_an_int"}', TokenUsage(
                    prompt_tokens=10, completion_tokens=5, total_tokens=15
                )
            return '{"value": 42, "label": "ok"}', TokenUsage(
                prompt_tokens=12, completion_tokens=6, total_tokens=18
            )

    budget = TokenBudget(max_total_tokens=100, max_calls=5)
    cache = LLMCache(tmp_path / "llm_cache")
    client = ProviderClient(
        provider=_FlakyProvider(),
        model="mock-model",
        budget=budget,
        cache=cache,
        max_retries=2,
    )

    res1 = client.generate_structured(
        role="architect",
        system_prompt="Return JSON.",
        user_prompt="Compute answer.",
        response_model=_SampleOut,
    )
    assert res1.parsed.value == 42
    assert res1.attempts == 2
    assert res1.cache_hit is False
    assert budget.calls_made == 2
    assert budget.spent_tokens == 33

    # Repeat call hits disk cache with zero extra calls
    res2 = client.generate_structured(
        role="architect",
        system_prompt="Return JSON.",
        user_prompt="Compute answer.",
        response_model=_SampleOut,
    )
    assert res2.cache_hit is True
    assert res2.parsed.value == 42
    assert calls == 2
    assert budget.cache_hits == 1

    # Prompt exceeding max_prompt_chars is rejected before calling provider
    with pytest.raises(ProviderError, match="minimize context"):
        client.generate_structured(
            role="architect",
            system_prompt="sys",
            user_prompt="x" * 30_000,
            response_model=_SampleOut,
        )


def test_provider_client_budget_and_structured_failure(tmp_path: Path) -> None:
    class _AlwaysBadProvider:
        provider_name = "mock"

        def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
            usage = TokenUsage(prompt_tokens=5, completion_tokens=5, total_tokens=10)
            return '{"bad": true}', usage

    client = ProviderClient(
        provider=_AlwaysBadProvider(),
        model="mock-model",
        budget=TokenBudget(max_total_tokens=1000, max_calls=10),
        max_retries=1,
    )
    with pytest.raises(StructuredOutputError):
        client.generate_structured(
            role="critic",
            system_prompt="sys",
            user_prompt="usr",
            response_model=_SampleOut,
            use_cache=False,
        )

    exhausted = ProviderClient(
        provider=_AlwaysBadProvider(),
        model="mock-model",
        budget=TokenBudget(max_total_tokens=10, max_calls=1, spent_tokens=10, calls_made=1),
    )
    with pytest.raises(BudgetExceededError):
        exhausted.generate_structured(
            role="critic",
            system_prompt="sys",
            user_prompt="usr",
            response_model=_SampleOut,
            use_cache=False,
        )


def test_independent_test_author_context_forbids_solution_fields() -> None:
    fields = set(TestAuthorContext.model_fields)
    forbidden = {"solution", "solution_patch", "patch_text", "edits", "wt_solution"}
    assert not (fields & forbidden)


def test_worktree_ops_path_allowlists_and_parsers(tmp_path: Path) -> None:
    (tmp_path / "src" / "pkg").mkdir(parents=True)
    (tmp_path / "src" / "pkg" / "mod.py").write_text("def a():\n    return 1\n", encoding="utf-8")

    with pytest.raises(WorktreeOpError, match="outside allowed prefixes"):
        apply_code_edits(
            tmp_path,
            [CodeEditOp(file_path="tests/test_x.py", action="create", content="pass\n")],
            allowed_prefixes=("src/",),
        )

    with pytest.raises(ValueError, match="escapes trusted root"):
        apply_code_edits(
            tmp_path,
            [CodeEditOp(file_path="src/../../escape.py", action="create", content="x=1")],
            allowed_prefixes=("src/",),
        )

    modified = apply_code_edits(
        tmp_path,
        [
            CodeEditOp(
                file_path="src/pkg/mod.py",
                action="replace",
                target="return 1",
                content="return 2",
            )
        ],
        allowed_prefixes=("src/",),
    )
    assert modified == ["src/pkg/mod.py"]
    assert "return 2" in (tmp_path / "src" / "pkg" / "mod.py").read_text(encoding="utf-8")

    counts = parse_pytest_counts("2 failed, 5 passed, 1 skipped in 0.42s")
    assert counts == {"passed": 5, "failed": 2, "error": 0, "skipped": 1}

    node_ids = parse_collected_node_ids(
        "tests/test_feat.py::test_one\ntests/test_feat.py::TestCls::test_two\n\n2 tests collected\n"
    )
    assert node_ids == ["tests/test_feat.py::test_one", "tests/test_feat.py::TestCls::test_two"]


def test_diversity_check_rejects_similar_and_accepts_distinct() -> None:
    p1 = ArchitectProposal(
        candidate_id="cand-01",
        title="Add JSON schema export to HelpFormatter",
        feature_summary="Export structured JSON representation of CLI help trees.",
        target_component="formatting",
        target_module="click.formatting",
        target_symbols=["HelpFormatter"],
        proposed_identifiers=["render_json", "structured_help"],
        rationale="Enables programmatic CLI inspection.",
        retrieval_query="HelpFormatter formatting",
    )
    similar = ArchitectProposal(
        candidate_id="cand-02",
        title="Add JSON export mode to HelpFormatter",
        feature_summary="Support structured JSON output of help trees.",
        target_component="formatting",
        target_module="click.formatting",
        target_symbols=["HelpFormatter"],
        proposed_identifiers=["render_json"],
        rationale="Duplicate",
        retrieval_query="HelpFormatter",
    )
    distinct = ArchitectProposal(
        candidate_id="cand-03",
        title="Add pre/post invocation lifecycle hooks to Command",
        feature_summary="Register callback observers before and after command execution.",
        target_component="core",
        target_module="click.core",
        target_symbols=["Command"],
        proposed_identifiers=["add_hook", "lifecycle_hooks"],
        rationale="Observability",
        retrieval_query="Command invoke",
    )

    assert check_candidate_diversity(similar, [p1]).is_diverse is False
    assert check_candidate_diversity(distinct, [p1]).is_diverse is True


def test_checkpoint_store_invalidation_and_cancellation(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "runs")
    snap = RepositorySnapshot(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        tree_hash="a" * 40,
        license_name="BSD-3-Clause",
        python_requires=">=3.10",
        baseline_passed=False,
        baseline_summary="test",
    )
    manifest = FactoryRunManifest(run_id="run-1", snapshot=snap)
    store.save_manifest(manifest)
    loaded_m = store.load_manifest("run-1")
    assert loaded_m.run_id == "run-1"

    cp = TaskRunCheckpoint(
        run_id="run-1",
        task_id="task-01",
        stage=TaskLifecycleState.SPECIFIED,
        spec=TaskSpec(
            task_id="task-01",
            title="Demo",
            instruction_md="Demo spec",
            acceptance_criteria=["a", "b"],
            frozen_hash="h" * 64,
        ),
        packaged_task_dir="outputs/tasks/demo",
    )
    cp.invalidate_from_spec()
    assert cp.packaged_task_dir is None
    assert cp.solution is None
    assert cp.tests is None
    store.save_task(cp)
    assert store.load_task("run-1", "task-01").stage == TaskLifecycleState.SPECIFIED

    assert store.is_cancelled("run-1") is False
    store.request_cancel("run-1")
    assert store.is_cancelled("run-1") is True

    # Verify resume honors cancellation flag cleanly
    class _NoopProvider:
        provider_name = "mock"

        def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
            raise AssertionError("Should not invoke LLM when cancelled")

    settings = Settings(output_dir=tmp_path)
    client = ProviderClient(provider=_NoopProvider(), model="mock")
    pipeline = TaskFactoryPipeline(
        settings=settings,
        client=client,
        workspaces_root=tmp_path / "ws",
    )
    resumed = pipeline.resume_run("run-1")
    assert resumed.status == "cancelled"

    # Also verify _check_cancelled raises PipelineCancelledError
    with pytest.raises(PipelineCancelledError):
        pipeline._check_cancelled("run-1")


def test_real_git_pipeline_state_machine_mocked_llm_e2e(tmp_path: Path) -> None:
    """Exercise full state machine with a disposable Git repo and scripted LLM."""
    ws_root = tmp_path / "ws"
    repo = ws_root / "click"
    (repo / "src" / "click").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "click"\nrequires-python = ">=3.11"\nlicense = "BSD-3-Clause"\n',
        encoding="utf-8",
    )
    (repo / "src" / "click" / "__init__.py").write_text(
        "from .greeter import greet as greet\n",
        encoding="utf-8",
    )
    (repo / "src" / "click" / "greeter.py").write_text(
        "def greet(name: str) -> str:\n    return f'Hello, {name}!'\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_basic.py").write_text(
        "from click import greet\n\n"
        "def test_greet_basic() -> None:\n"
        "    assert greet('World') == 'Hello, World!'\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "remote", "add", "origin", DEFAULT_UPSTREAM_URL],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    seen_prompts_by_role: dict[str, str] = {}

    class _ScriptedProvider:
        provider_name = "scripted"

        def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
            seen_prompts_by_role[request.role] = request.user_prompt
            usage = TokenUsage(prompt_tokens=20, completion_tokens=15, total_tokens=35)
            if request.role == "task_architect":
                return (
                    json.dumps(
                        {
                            "proposals": [
                                {
                                    "candidate_id": "cand-01",
                                    "title": "Add uppercase parameter to greet",
                                    "feature_summary": (
                                        "Allow greet(name, uppercase=True) to return "
                                        "an uppercased greeting."
                                    ),
                                    "target_component": "greeter",
                                    "target_module": "click.greeter",
                                    "target_symbols": ["greet"],
                                    "proposed_identifiers": ["uppercase"],
                                    "rationale": "Simple greeting formatting extension.",
                                    "retrieval_query": "greet",
                                }
                            ]
                        }
                    ),
                    usage,
                )
            if request.role == "novelty_critic":
                return (
                    json.dumps(
                        {
                            "candidate_id": "cand-01",
                            "accepted": True,
                            "is_new_feature": True,
                            "is_bug_fix": False,
                            "novelty_status": "NOVEL",
                            "rejection_reason": None,
                            "notes": "Novel parameter.",
                        }
                    ),
                    usage,
                )
            if request.role == "specification_agent":
                return (
                    json.dumps(
                        {
                            "slug": "click-greet-uppercase",
                            "title": "Add uppercase parameter to greet",
                            "instruction_md": (
                                "Update `click.greeter.greet(name: str, "
                                "uppercase: bool = False) -> str` so when "
                                "`uppercase=True`, the returned greeting is uppercased."
                            ),
                            "acceptance_criteria": [
                                "greet('Ada') returns 'Hello, Ada!' by default.",
                                "greet('Ada', uppercase=True) returns 'HELLO, ADA!'.",
                            ],
                            "constraints": ["Preserve existing signature compatibility."],
                            "public_interface_summary": (
                                "greet(name: str, uppercase: bool = False) -> str"
                            ),
                        }
                    ),
                    usage,
                )
            if request.role == "solution_engineer":
                return (
                    json.dumps(
                        {
                            "summary": "Add uppercase parameter to greet.",
                            "edits": [
                                {
                                    "file_path": "src/click/greeter.py",
                                    "action": "replace",
                                    "target": (
                                        "def greet(name: str) -> str:\n"
                                        "    return f'Hello, {name}!'"
                                    ),
                                    "content": (
                                        "def greet(name: str, uppercase: bool = False) -> str:\n"
                                        "    msg = f'Hello, {name}!'\n"
                                        "    return msg.upper() if uppercase else msg"
                                    ),
                                }
                            ],
                        }
                    ),
                    usage,
                )
            if request.role == "independent_test_engineer":
                return (
                    json.dumps(
                        {
                            "test_file_path": "tests/test_feature_click_greet_uppercase.py",
                            "test_code": (
                                "from click import greet\n\n"
                                "def test_greet_uppercase_true() -> None:\n"
                                "    assert greet('Ada', uppercase=True) == 'HELLO, ADA!'\n\n"
                                "def test_greet_uppercase_false() -> None:\n"
                                "    assert greet('Ada', uppercase=False) == 'Hello, Ada!'\n"
                            ),
                            "intended_test_names": [
                                "test_greet_uppercase_true",
                                "test_greet_uppercase_false",
                            ],
                            "rationale": "Verifies uppercase behavior and default preservation.",
                        }
                    ),
                    usage,
                )
            raise AssertionError(f"Unexpected role: {request.role}")

    settings = Settings(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=sha,
        workspace_dir=Path("click"),
        output_dir=tmp_path / "outputs",
    )
    client = ProviderClient(
        provider=_ScriptedProvider(),
        model="scripted-model",
        budget=TokenBudget(max_total_tokens=50_000),
    )
    pipeline = TaskFactoryPipeline(
        settings=settings,
        client=client,
        workspaces_root=ws_root,
    )
    manifest = pipeline.run(max_tasks=1, pool_size=1, max_retries=2, use_cache=False)

    if manifest.status != "completed":
        details = [
            pipeline.checkpoints.load_task(manifest.run_id, tid).model_dump_json(indent=2)
            for tid in manifest.task_ids
        ]
        raise AssertionError(
            f"status={manifest.status} critic={manifest.critic_decisions} tasks={details}"
        )

    assert manifest.status == "completed"
    assert len(manifest.accepted_task_ids) == 1
    cp = pipeline.checkpoints.load_task(manifest.run_id, manifest.accepted_task_ids[0])
    assert cp.stage == TaskLifecycleState.ACCEPTED
    assert cp.diagnostic is not None
    assert cp.diagnostic.passed is True
    assert cp.diagnostic.nop_reward == 0.0
    assert cp.diagnostic.oracle_reward == 1.0
    assert cp.lint_findings == []
    assert cp.packaged_task_dir is not None
    assert (Path(cp.packaged_task_dir) / "solution" / "solution.patch").is_file()
    assert (Path(cp.packaged_task_dir) / "tests" / "fail_to_pass.json").is_file()

    # Verify independent test author never received solution code/edits
    test_prompt = seen_prompts_by_role["independent_test_engineer"]
    assert "msg.upper()" not in test_prompt
    assert "solution.patch" not in test_prompt


def test_extract_file_excerpt_skips_python_keywords(tmp_path: Path) -> None:
    src_file = tmp_path / "src" / "sample.py"
    src_file.parent.mkdir(parents=True)
    filler = "\n".join(f"# def padding line {i}" for i in range(60))
    src_file.write_text(
        f"{filler}\nclass TargetWidget:\n    def render_payload(self) -> int:\n        return 42\n",
        encoding="utf-8",
    )
    excerpt = _extract_file_excerpt(
        tmp_path,
        [
            CodeEditOp(
                file_path="src/sample.py",
                action="replace",
                target="def TargetWidget:\n    return 0",
                content="def TargetWidget:\n    return 1",
            )
        ],
    )
    assert "TargetWidget" in excerpt
    assert "render_payload" in excerpt


def test_ast_symbol_edits_and_atomic_rollback(tmp_path: Path) -> None:
    src_file = tmp_path / "src" / "widget.py"
    src_file.parent.mkdir(parents=True)
    initial = (
        "class Widget:\n"
        "    def value(self) -> int:\n"
        "        return 1\n"
    )
    src_file.write_text(initial, encoding="utf-8")

    # Insert a new method cleanly via AST class span + replace_symbol method
    modified = apply_code_edits(
        tmp_path,
        [
            CodeEditOp(
                file_path="src/widget.py",
                action="insert_method",
                symbol="Widget",
                content="def doubled(self) -> int:\n    return self.value() * 2",
            ),
            CodeEditOp(
                file_path="src/widget.py",
                action="replace_symbol",
                symbol="Widget.value",
                content="def value(self) -> int:\n    return 5",
            ),
        ],
        allowed_prefixes=("src/",),
    )
    assert modified == ["src/widget.py"]
    updated = src_file.read_text(encoding="utf-8")
    assert "return 5" in updated
    assert "def doubled(self) -> int:" in updated

    # Multi-op failure must roll back all earlier ops atomically
    before_fail = updated
    with pytest.raises(WorktreeOpError, match="AST"):
        apply_code_edits(
            tmp_path,
            [
                CodeEditOp(
                    file_path="src/widget.py",
                    action="append_module",
                    content="HELPER_FLAG = True",
                ),
                CodeEditOp(
                    file_path="src/widget.py",
                    action="replace_symbol",
                    symbol="Widget.missing_method",
                    content="def missing_method(self): pass",
                ),
            ],
            allowed_prefixes=("src/",),
        )
    assert src_file.read_text(encoding="utf-8") == before_fail


def test_provider_client_quota_fallback_and_openai_compat(tmp_path: Path) -> None:
    seen_models: list[str] = []

    class _QuotaFailPrimaryProvider:
        provider_name = "gemini"

        def complete_json(self, request: LLMRequest) -> tuple[str, TokenUsage]:
            seen_models.append(request.model)
            if request.model == "gemini/gemini-2.5-flash":
                raise ProviderError(
                    "Gemini API error (429): Quota exceeded for requests per day limit: 500"
                )
            return '{"value": 7, "label": "fallback-ok"}', TokenUsage(
                prompt_tokens=11, completion_tokens=5, total_tokens=16
            )

    client = ProviderClient(
        provider=_QuotaFailPrimaryProvider(),
        model="gemini/gemini-2.5-flash",
        fallback_models=["gemini/gemini-3.1-flash-lite"],
        cache=LLMCache(tmp_path / "fallback_cache"),
        budget=TokenBudget(max_total_tokens=1000, max_calls=5),
    )
    res = client.generate_structured(
        role="architect",
        system_prompt="sys",
        user_prompt="usr",
        response_model=_SampleOut,
    )
    assert res.parsed.value == 7
    assert res.model == "gemini/gemini-3.1-flash-lite"
    assert client.models_used == ["gemini/gemini-3.1-flash-lite"]
    assert seen_models == ["gemini/gemini-2.5-flash", "gemini/gemini-3.1-flash-lite"]

    def _openai_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == "Bearer sk-test-openai"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"value": 9, "label": "oa"}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            },
            request=request,
        )

    oa = OpenAICompatibleProvider(
        api_key="sk-test-openai", transport=httpx.MockTransport(_openai_handler)
    )
    raw, usage = oa.complete_json(
        LLMRequest(
            role="test",
            model="openai/gpt-4o-mini",
            system_prompt="sys",
            user_prompt="usr",
            schema_name="_SampleOut",
        )
    )
    assert '"oa"' in raw
    assert usage.total_tokens == 8
