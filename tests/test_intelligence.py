"""Unit and Click integration tests for the Repository Intelligence Engine."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from reposmith.cli import app
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL
from reposmith.intelligence import (
    NoveltyStatus,
    RepoKnowledgeGraph,
    analyze_repository,
    check_feature_novelty,
    retrieve_context,
)
from reposmith.intelligence.ast_mapper import discover_public_api, map_repository_ast
from reposmith.intelligence.cache import load_cached_analysis, save_cached_analysis
from reposmith.intelligence.dependency_graph import build_dependency_graph
from reposmith.intelligence.doc_inventory import build_documentation_inventory
from reposmith.intelligence.opportunity_engine import discover_feature_opportunities
from reposmith.intelligence.test_mapper import map_tests
from reposmith.schemas import RepositorySnapshot
from typer.testing import CliRunner

CLICK_WS = Path(__file__).resolve().parent.parent / "workspaces" / "click"


def _build_synthetic_repo(root: Path) -> None:
    pkg = root / "src" / "samplepkg"
    pkg.mkdir(parents=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "samplepkg"\nrequires-python = ">=3.11"\n',
        encoding="utf-8",
    )
    (pkg / "__init__.py").write_text(
        '"""Sample package."""\n'
        "from .core import Engine as Engine\n"
        "from .types import BaseCodec as BaseCodec\n"
        "from .types import JsonCodec as JsonCodec\n",
        encoding="utf-8",
    )
    (pkg / "types.py").write_text(
        '"""Codec types."""\n\n'
        "class BaseCodec:\n"
        '    """Base codec."""\n'
        "    def encode(self, value: str) -> str:\n"
        "        return value\n\n"
        "class JsonCodec(BaseCodec):\n"
        "    pass\n\n"
        "class CsvCodec(BaseCodec):\n"
        "    pass\n",
        encoding="utf-8",
    )
    (pkg / "core.py").write_text(
        '"""Core execution engine."""\n'
        "from typing import TYPE_CHECKING\n"
        "from .types import BaseCodec\n\n"
        "if TYPE_CHECKING:\n"
        "    from .helpers import DebugHelper\n\n"
        "def cached_decorator(fn):\n"
        "    return fn\n\n"
        "class Engine:\n"
        '    """Main engine."""\n'
        "    def __init__(self, name: str, *, strict: bool = False, retries: int = 1, "
        "codec: BaseCodec | None = None) -> None:\n"
        "        self.name = name\n"
        "        self.strict = strict\n\n"
        "    @cached_decorator\n"
        "    def invoke(self, payload: str) -> str:\n"
        "        return payload\n",
        encoding="utf-8",
    )
    (pkg / "helpers.py").write_text(
        "class DebugHelper:\n    pass\n",
        encoding="utf-8",
    )
    tests_dir = root / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_core.py").write_text(
        "from samplepkg import Engine, JsonCodec\n\n"
        "def test_engine_invoke() -> None:\n"
        "    assert Engine('demo').invoke('x') == 'x'\n\n"
        "def test_json_codec() -> None:\n"
        "    assert JsonCodec().encode('a') == 'a'\n",
        encoding="utf-8",
    )
    docs_dir = root / "docs"
    docs_dir.mkdir()
    (docs_dir / "guide.md").write_text(
        "# Engine Guide\n\nConfigure `strict` mode and `retries` on `Engine`.\n",
        encoding="utf-8",
    )


def test_synthetic_repo_ast_graph_tests_novelty_and_cache(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    _build_synthetic_repo(repo_root)

    pkg_name, modules = map_repository_ast(repo_root)
    assert pkg_name == "samplepkg"
    assert len(modules) == 4

    core_mod = next(m for m in modules if m.module_name == "samplepkg.core")
    assert any(imp.is_type_checking_only for imp in core_mod.imports)
    engine_cls = next(c for c in core_mod.classes if c.name == "Engine")
    invoke_fn = next(m for m in engine_cls.methods if m.name == "invoke")
    assert "cached_decorator" in invoke_fn.decorators

    public_api = discover_public_api(pkg_name, modules)
    pub_names = {p.public_name for p in public_api}
    assert "samplepkg.Engine" in pub_names
    assert "samplepkg.JsonCodec" in pub_names

    dep_graph = build_dependency_graph(modules, public_api)
    assert ("samplepkg.core", "samplepkg.types") in dep_graph.edges

    test_map = map_tests(
        repo_root=repo_root,
        package_name=pkg_name,
        modules=modules,
        public_api=public_api,
    )
    assert test_map.total_test_functions == 2
    assert "samplepkg.Engine" in test_map.symbol_to_tests

    docs = build_documentation_inventory(
        repo_root=repo_root,
        modules=modules,
        public_api=public_api,
    )
    assert docs.doc_files == ["docs/guide.md"]

    # Novelty check rejects existing `strict` parameter and accepts novel feature
    dup = check_feature_novelty(
        title="Add strict validation parameter to Engine",
        summary="Support strict flag on Engine.",
        proposed_identifiers=["strict"],
        modules=modules,
        public_api=public_api,
        documentation=docs,
        test_mapping=test_map,
    )
    assert dup.status == NoveltyStatus.ALREADY_EXISTS
    assert not dup.is_novel

    novel = check_feature_novelty(
        title="Add async telemetry hook to Engine",
        summary="Register observer callbacks around Engine execution.",
        proposed_identifiers=["telemetry_observer"],
        modules=modules,
        public_api=public_api,
        documentation=docs,
        test_mapping=test_map,
    )
    assert novel.status == NoveltyStatus.NOVEL
    assert novel.is_novel

    extended = check_feature_novelty(
        title="Add telemetry hook beside Engine.evaluate",
        summary="Register an observer without replacing Engine.evaluate.",
        proposed_identifiers=["evaluate", "telemetry_observer"],
        anchor_symbols=["evaluate"],
        modules=modules,
        public_api=public_api,
        documentation=docs,
        test_mapping=test_map,
    )
    assert extended.status == NoveltyStatus.NOVEL

    opps = discover_feature_opportunities(
        package_name=pkg_name,
        modules=modules,
        public_api=public_api,
        dependency_graph=dep_graph,
        test_mapping=test_map,
        documentation=docs,
    )
    assert len(opps) >= 2
    assert all(o.novelty.status != NoveltyStatus.ALREADY_EXISTS for o in opps)

    snapshot = RepositorySnapshot(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        tree_hash="a" * 40,
        license_name="BSD-3-Clause",
        python_requires=">=3.11",
        baseline_passed=False,
        baseline_summary="synthetic",
    )
    graph = RepoKnowledgeGraph(
        package_name=pkg_name,
        snapshot=snapshot,
        modules=modules,
        public_api=public_api,
        dependency_graph=dep_graph,
        test_mapping=test_map,
        documentation=docs,
        opportunities=opps,
    )
    bundle = retrieve_context(
        repo_root=repo_root,
        graph=graph,
        query="Engine invoke strict",
        token_budget_chars=2500,
    )
    assert 0 < bundle.total_chars <= 2500
    assert any(s.symbol_name == "Engine" for s in bundle.snippets)

    cache_root = tmp_path / "cache"
    save_cached_analysis(cache_root, graph)
    hit = load_cached_analysis(
        cache_root,
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        expected_tree_hash="a" * 40,
    )
    assert hit is not None
    assert hit.package_name == "samplepkg"

    miss = load_cached_analysis(
        cache_root,
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        expected_tree_hash="b" * 40,
    )
    assert miss is None


@pytest.mark.skipif(not (CLICK_WS / ".git").exists(), reason="Click workspace not cloned")
def test_click_intelligence_integration_and_cli(tmp_path: Path) -> None:
    cache_root = tmp_path / "cache"
    graph, hit1 = analyze_repository(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        workspaces_root=CLICK_WS.parent,
        workspace_dir=Path("click"),
        cache_root=cache_root,
        use_cache=True,
        max_opportunities=10,
    )
    assert hit1 is False
    assert graph.package_name == "click"
    assert len(graph.modules) >= 15
    pub_names = {p.public_name for p in graph.public_api}
    assert {"click.Command", "click.Option", "click.Choice", "click.Context"} <= pub_names
    assert len(graph.dependency_graph.components) >= 6
    assert graph.test_mapping.total_test_functions >= 400
    assert len(graph.opportunities) >= 5
    assert len({o.target_component for o in graph.opportunities}) >= 4

    # Verify cache hit on second call
    _, hit2 = analyze_repository(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        workspaces_root=CLICK_WS.parent,
        workspace_dir=Path("click"),
        cache_root=cache_root,
        use_cache=True,
    )
    assert hit2 is True

    # Novelty check catches already-existing Click features (`show_default`, `to_info_dict`)
    existing = check_feature_novelty(
        title="Add show_default and to_info_dict support",
        summary="Show default value in help text and export info dict.",
        proposed_identifiers=["show_default", "to_info_dict"],
        modules=graph.modules,
        public_api=graph.public_api,
        documentation=graph.documentation,
        test_mapping=graph.test_mapping,
    )
    assert existing.status == NoveltyStatus.ALREADY_EXISTS

    # Retrieval respects budget and returns Choice/Command/Option snippets
    bundle = retrieve_context(
        repo_root=CLICK_WS,
        graph=graph,
        query="Option Choice Command",
        token_budget_chars=8000,
    )
    assert 0 < bundle.total_chars <= 8000
    assert any(s.symbol_name in {"Command", "Option", "Choice"} for s in bundle.snippets)

    # CLI inspect --json emits valid RepoKnowledgeGraph JSON
    runner = CliRunner()
    out_file = tmp_path / "inspect.json"
    result = runner.invoke(
        app,
        ["inspect", "--output", str(out_file), "--json"],
    )
    assert result.exit_code == 0
    parsed = RepoKnowledgeGraph.model_validate(json.loads(result.stdout))
    assert parsed.snapshot.base_commit == DEFAULT_BASE_COMMIT
    assert out_file.is_file()
