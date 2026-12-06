"""RepositoryAnalyst: retrieves repository knowledge graph and bounded context."""

from __future__ import annotations

from pathlib import Path

from reposmith.agents.contracts import AnalystReport
from reposmith.intelligence import RepoKnowledgeGraph, analyze_repository, retrieve_context
from reposmith.intelligence.models import ContextBundle


class RepositoryAnalyst:
    """Logical agent that ingests the pinned repository and retrieves minimal context."""

    def __init__(
        self,
        *,
        upstream_url: str,
        base_commit: str,
        workspaces_root: Path,
        workspace_dir: Path,
        cache_root: Path,
        allow_unapproved: bool = False,
    ) -> None:
        self.upstream_url = upstream_url
        self.base_commit = base_commit
        self.workspaces_root = workspaces_root.resolve()
        self.workspace_dir = workspace_dir
        self.cache_root = cache_root.resolve()
        self.allow_unapproved = allow_unapproved

    def analyze(
        self, *, use_cache: bool = True, max_opportunities: int = 12
    ) -> tuple[RepoKnowledgeGraph, AnalystReport]:
        graph, cache_hit = analyze_repository(
            upstream_url=self.upstream_url,
            base_commit=self.base_commit,
            workspaces_root=self.workspaces_root,
            workspace_dir=self.workspace_dir,
            cache_root=self.cache_root,
            use_cache=use_cache,
            max_opportunities=max_opportunities,
            allow_unapproved=self.allow_unapproved,
        )
        comp_summaries = [
            f"{c.component_name}: modules={c.modules}, apis={c.public_api_count}, "
            f"key_symbols={c.key_symbols[:5]}"
            for c in graph.dependency_graph.components
        ]
        report = AnalystReport(
            snapshot=graph.snapshot,
            package_name=graph.package_name,
            component_summaries=comp_summaries,
            opportunities=graph.opportunities,
            cache_hit=cache_hit,
        )
        return graph, report

    def retrieve(
        self,
        *,
        repo_root: Path,
        graph: RepoKnowledgeGraph,
        query: str,
        token_budget_chars: int = 12_000,
        max_snippets: int = 6,
    ) -> ContextBundle:
        return retrieve_context(
            repo_root=repo_root,
            graph=graph,
            query=query,
            token_budget_chars=token_budget_chars,
            max_snippets=max_snippets,
        )
