"""Commit-SHA keyed cache for RepoKnowledgeGraph artifacts."""

from __future__ import annotations

import re
from pathlib import Path

from reposmith.intelligence.models import RepoKnowledgeGraph
from reposmith.schemas import ensure_within_root


def _repo_slug(upstream_url: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", upstream_url.replace("https://", "").strip("/"))
    return cleaned or "repo"


def cache_path_for(cache_root: Path, *, upstream_url: str, base_commit: str) -> Path:
    """Return validated cache file path keyed by repository slug and 40-char commit SHA."""
    slug = _repo_slug(upstream_url)
    rel = Path(slug) / f"{base_commit.lower()}.json"
    return ensure_within_root(cache_root, rel)


def load_cached_analysis(
    cache_root: Path,
    *,
    upstream_url: str,
    base_commit: str,
    expected_tree_hash: str,
) -> RepoKnowledgeGraph | None:
    """Load cached RepoKnowledgeGraph if commit SHA and tree hash match."""
    path = cache_path_for(cache_root, upstream_url=upstream_url, base_commit=base_commit)
    if not path.is_file():
        return None
    graph = RepoKnowledgeGraph.model_validate_json(path.read_text(encoding="utf-8"))
    if (
        graph.snapshot.base_commit != base_commit.lower()
        or graph.snapshot.tree_hash != expected_tree_hash.lower()
    ):
        return None
    return graph


def save_cached_analysis(cache_root: Path, graph: RepoKnowledgeGraph) -> Path:
    """Persist RepoKnowledgeGraph atomically under commit-SHA cache key."""
    path = cache_path_for(
        cache_root,
        upstream_url=graph.snapshot.upstream_url,
        base_commit=graph.snapshot.base_commit,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    tmp_path.replace(path)
    return path
