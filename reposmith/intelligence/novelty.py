"""Deterministic novelty checker verifying proposals against existing code and docs."""

from __future__ import annotations

import re

from reposmith.intelligence.models import (
    DocumentationInventory,
    ModuleSummary,
    NoveltyCheckResult,
    NoveltyStatus,
    PublicApiEntry,
    TestMapping,
)

_GENERIC_WORDS: frozenset[str] = frozenset(
    {
        "add",
        "new",
        "support",
        "feature",
        "allow",
        "enable",
        "provide",
        "option",
        "options",
        "command",
        "commands",
        "parameter",
        "parameters",
        "argument",
        "function",
        "method",
        "class",
        "module",
        "with",
        "from",
        "into",
        "that",
        "this",
        "when",
        "for",
        "and",
        "the",
    }
)


def _norm_tokens(text: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    tokens: set[str] = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", spaced):
        for part in word.lower().split("_"):
            if len(part) >= 3 and part not in _GENERIC_WORDS:
                tokens.add(part)
    return tokens


def check_feature_novelty(
    *,
    title: str,
    summary: str,
    proposed_identifiers: list[str],
    modules: list[ModuleSummary],
    public_api: list[PublicApiEntry],
    documentation: DocumentationInventory,
    test_mapping: TestMapping,
    anchor_symbols: list[str] | None = None,
) -> NoveltyCheckResult:
    """Evaluate whether a proposed feature already exists in AST symbols, docs, or tests.

    ``anchor_symbols`` are existing hosts the feature is allowed to extend. Matching
    those names is expected and is not treated as proof the feature already exists.
    """
    proposal_tokens = _norm_tokens(f"{title} {summary} {' '.join(proposed_identifiers)}")
    lowered_ids = {ident.strip().lower() for ident in proposed_identifiers if ident.strip()}
    anchors = {
        symbol.split(".")[-1].strip().lower()
        for symbol in (anchor_symbols or [])
        if symbol.strip()
    }
    novel_ids = {ident for ident in lowered_ids if ident not in anchors}

    matched_symbols: list[str] = []
    matched_docs: list[str] = []
    reasons: list[str] = []

    existing_identifiers: dict[str, str] = {}
    for entry in public_api:
        loc = f"{entry.defined_in_file}:{entry.start_line}"
        existing_identifiers[entry.short_name.lower()] = f"{entry.public_name} ({loc})"
    for mod in modules:
        for cls in mod.classes:
            for method in cls.methods:
                loc = f"{cls.file_path}:{method.start_line}"
                existing_identifiers[method.name.lower()] = f"{cls.name}.{method.name} ({loc})"
                for param in method.signature.parameters:
                    if not param.name.startswith("_") and param.name not in {
                        "self",
                        "cls",
                        "args",
                        "kwargs",
                    }:
                        existing_identifiers.setdefault(
                            param.name.lower(),
                            f"{cls.name}.{method.name}({param.name}) ({loc})",
                        )
        for fn in mod.functions:
            existing_identifiers.setdefault(
                fn.name.lower(),
                f"{mod.module_name}.{fn.name} ({mod.file_path}:{fn.start_line})",
            )

    exact_hits = [
        existing_identifiers[ident]
        for ident in sorted(novel_ids)
        if ident in existing_identifiers
    ]
    if exact_hits:
        matched_symbols.extend(exact_hits[:8])
        reasons.append(f"Exact identifier match with existing symbol/parameter: {exact_hits[0]}")

    best_doc_overlap = 0.0
    for item in documentation.existing_features:
        item_tokens = set(item.keywords) | _norm_tokens(item.name)
        if not proposal_tokens or not item_tokens:
            continue
        overlap = len(proposal_tokens & item_tokens) / max(len(proposal_tokens), 1)
        if item.source_type in {"doc", "changelog"} and overlap >= 0.45:
            matched_docs.append(f"{item.name} ({item.evidence_path})")
            best_doc_overlap = max(best_doc_overlap, overlap)
        elif item.source_type == "code" and overlap >= 0.6:
            matched_symbols.append(f"{item.name} ({item.evidence_path})")
            best_doc_overlap = max(best_doc_overlap, overlap)

    matching_tests = [
        tc.node_id
        for tc in test_mapping.test_cases
        if novel_ids and any(ident in tc.name.lower() for ident in novel_ids if len(ident) >= 5)
    ]
    if len(matching_tests) >= 2:
        reasons.append(
            f"Multiple existing tests reference proposed identifier(s): {matching_tests[0]}"
        )

    overlap_score = min(
        1.0,
        max(
            0.85 if exact_hits else 0.0,
            0.70 if len(matching_tests) >= 2 else 0.0,
            best_doc_overlap,
        ),
    )

    if exact_hits or overlap_score >= 0.70:
        status = NoveltyStatus.ALREADY_EXISTS
        is_novel = False
    elif overlap_score >= 0.35 or matching_tests:
        status = NoveltyStatus.PARTIAL_OVERLAP
        is_novel = False
    else:
        status = NoveltyStatus.NOVEL
        is_novel = True
        if not reasons:
            reasons.append("No matching public symbol, parameter, doc heading, or test found.")

    return NoveltyCheckResult(
        proposal_title=title,
        status=status,
        is_novel=is_novel,
        overlap_score=round(overlap_score, 3),
        matched_symbols=sorted(set(matched_symbols))[:8],
        matched_docs=sorted(set(matched_docs))[:8],
        reasons=reasons,
    )
