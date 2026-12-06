"""Orchestrated Repository Intelligence Engine entrypoint."""

from __future__ import annotations

from pathlib import Path

from reposmith.intelligence.ast_mapper import discover_public_api, map_repository_ast
from reposmith.intelligence.cache import load_cached_analysis, save_cached_analysis
from reposmith.intelligence.dependency_graph import build_dependency_graph
from reposmith.intelligence.doc_inventory import build_documentation_inventory
from reposmith.intelligence.models import RepoKnowledgeGraph
from reposmith.intelligence.opportunity_engine import discover_feature_opportunities
from reposmith.intelligence.test_mapper import map_tests
from reposmith.sandbox.git_workspace import GitWorkspaceManager


def analyze_repository(
    *,
    upstream_url: str,
    base_commit: str,
    workspaces_root: Path,
    workspace_dir: Path,
    cache_root: Path,
    use_cache: bool = True,
    max_opportunities: int = 10,
    allow_unapproved: bool = False,
) -> tuple[RepoKnowledgeGraph, bool]:
    """Ingest a pinned repository and build or load its RepoKnowledgeGraph.

    Returns `(knowledge_graph, cache_hit)`.
    """
    git_mgr = GitWorkspaceManager(workspaces_root)
    snapshot = git_mgr.ensure_pinned_clone(
        upstream_url=upstream_url,
        base_commit=base_commit,
        workspace_dir=workspace_dir,
        allow_unapproved=allow_unapproved,
    )
    resolved_workspace = git_mgr.resolve_workspace_path(workspace_dir)

    if use_cache:
        cached = load_cached_analysis(
            cache_root,
            upstream_url=snapshot.upstream_url,
            base_commit=snapshot.base_commit,
            expected_tree_hash=snapshot.tree_hash,
        )
        if cached is not None:
            return cached, True

    package_name, modules = map_repository_ast(resolved_workspace)
    public_api = discover_public_api(package_name, modules)
    dep_graph = build_dependency_graph(modules, public_api)
    test_mapping = map_tests(
        repo_root=resolved_workspace,
        package_name=package_name,
        modules=modules,
        public_api=public_api,
    )
    docs = build_documentation_inventory(
        repo_root=resolved_workspace,
        modules=modules,
        public_api=public_api,
    )
    opportunities = discover_feature_opportunities(
        package_name=package_name,
        modules=modules,
        public_api=public_api,
        dependency_graph=dep_graph,
        test_mapping=test_mapping,
        documentation=docs,
        max_opportunities=max_opportunities,
    )

    graph = RepoKnowledgeGraph(
        package_name=package_name,
        snapshot=snapshot,
        modules=modules,
        public_api=public_api,
        dependency_graph=dep_graph,
        test_mapping=test_mapping,
        documentation=docs,
        opportunities=opportunities,
    )
    save_cached_analysis(cache_root, graph)
    return graph, False
