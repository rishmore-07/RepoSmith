"""Repository intelligence: AST symbol map, tests, dependencies, retrieval, and opportunities."""

from reposmith.intelligence.analyzer import analyze_repository
from reposmith.intelligence.models import (
    ContextBundle,
    FeatureOpportunity,
    NoveltyCheckResult,
    NoveltyStatus,
    RepoKnowledgeGraph,
)
from reposmith.intelligence.novelty import check_feature_novelty
from reposmith.intelligence.retriever import retrieve_context

__all__ = [
    "ContextBundle",
    "FeatureOpportunity",
    "NoveltyCheckResult",
    "NoveltyStatus",
    "RepoKnowledgeGraph",
    "analyze_repository",
    "check_feature_novelty",
    "retrieve_context",
]
