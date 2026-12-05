"""Deterministic, token-budgeted context retrieval over the RepoKnowledgeGraph."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from reposmith.intelligence.models import (
    ContextBundle,
    ContextSnippet,
    RepoKnowledgeGraph,
)

_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,}")


def _tokenize(text: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(spaced):
        for part in raw.lower().split("_"):
            if len(part) >= 2:
                tokens.append(part)
    return tokens


def _slice_lines(file_path: Path, start_line: int, end_line: int, max_lines: int = 80) -> str:
    lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    start_idx = max(0, start_line - 1)
    capped_end = min(len(lines), min(end_line, start_idx + max_lines))
    numbered = [f"{i + 1}: {lines[i]}" for i in range(start_idx, capped_end)]
    if end_line > capped_end:
        numbered.append(f"... ({end_line - capped_end} additional lines omitted)")
    return "\n".join(numbered)


def _is_overload_stub(decorators: list[str], start_line: int, end_line: int) -> bool:
    if any(d == "overload" or d.endswith(".overload") for d in decorators):
        return True
    return end_line - start_line <= 1


def retrieve_context(
    *,
    repo_root: Path,
    graph: RepoKnowledgeGraph,
    query: str,
    token_budget_chars: int = 12000,
    max_snippets: int = 8,
    max_per_file: int = 2,
) -> ContextBundle:
    """Retrieve minimal ranked source/doc snippets within a strict character budget."""
    query_tokens = _tokenize(query)
    if not query_tokens:
        return ContextBundle(
            query=query,
            token_budget_chars=token_budget_chars,
            total_chars=0,
        )
    query_set = set(query_tokens)

    scored_candidates: list[tuple[float, str, str, int, int, str]] = []

    for mod in graph.modules:
        centrality = graph.dependency_graph.in_degree.get(mod.module_name, 0)
        mod_tokens = set(_tokenize(f"{mod.module_name} {mod.docstring_summary}"))

        for cls in mod.classes:
            cls_text = " ".join(
                [
                    cls.name,
                    " ".join(cls.bases),
                    cls.docstring_summary,
                    " ".join(m.name for m in cls.methods[:12]),
                ]
            )
            cls_tokens = set(_tokenize(cls_text)) | mod_tokens
            overlap = query_set & cls_tokens
            if not overlap:
                continue
            name_bonus = 3.0 if cls.name.lower() in query_set else 0.0
            score = len(overlap) * 1.5 + name_bonus + min(centrality, 10) * 0.1
            reason = f"Matched tokens: {', '.join(sorted(overlap))}"
            scored_candidates.append(
                (score, cls.file_path, cls.qualname, cls.start_line, cls.end_line, reason)
            )

        for fn in mod.functions:
            if _is_overload_stub(fn.decorators, fn.start_line, fn.end_line):
                continue
            param_names = " ".join(p.name for p in fn.signature.parameters)
            fn_tokens = (
                set(_tokenize(f"{fn.name} {param_names} {fn.docstring_summary}")) | mod_tokens
            )
            overlap = query_set & fn_tokens
            if not overlap:
                continue
            name_bonus = 2.5 if fn.name.lower() in query_set else 0.0
            score = len(overlap) * 1.4 + name_bonus + min(centrality, 10) * 0.08
            reason = f"Matched tokens: {', '.join(sorted(overlap))}"
            scored_candidates.append(
                (score, fn.file_path, fn.qualname, fn.start_line, fn.end_line, reason)
            )

    for sec in graph.documentation.sections:
        sec_tokens = set(_tokenize(f"{sec.title} {sec.summary}"))
        overlap = query_set & sec_tokens
        if not overlap:
            continue
        score = len(overlap) * 1.1
        reason = f"Doc section match: {', '.join(sorted(overlap))}"
        scored_candidates.append(
            (score, sec.file_path, f"doc:{sec.title}", sec.start_line, sec.start_line + 25, reason)
        )

    scored_candidates.sort(key=lambda item: (-item[0], item[1], item[3]))

    snippets: list[ContextSnippet] = []
    seen_symbols: set[tuple[str, str]] = set()
    file_counts: dict[str, int] = defaultdict(int)
    total_chars = 0
    related_tests: set[str] = set()

    for score, rel_path, sym_name, start_line, end_line, reason in scored_candidates:
        if len(snippets) >= max_snippets:
            break
        if file_counts[rel_path] >= max_per_file:
            continue
        sym_key = (rel_path, sym_name)
        if sym_key in seen_symbols:
            continue
        abs_path = (repo_root / rel_path).resolve()
        if not abs_path.is_file():
            continue

        content = _slice_lines(abs_path, start_line, end_line)
        if not content:
            continue
        if total_chars + len(content) > token_budget_chars and snippets:
            continue
        if len(content) > token_budget_chars:
            content = content[:token_budget_chars]

        seen_symbols.add(sym_key)
        file_counts[rel_path] += 1
        total_chars += len(content)
        snippets.append(
            ContextSnippet(
                file_path=rel_path,
                symbol_name=sym_name,
                start_line=start_line,
                end_line=end_line,
                score=round(score, 3),
                reason=reason,
                content=content,
            )
        )

        short_sym = sym_name.split(".")[-1]
        for pub_name, test_ids in graph.test_mapping.symbol_to_tests.items():
            if pub_name.endswith(f".{short_sym}"):
                related_tests.update(test_ids[:5])

    return ContextBundle(
        query=query,
        token_budget_chars=token_budget_chars,
        total_chars=total_chars,
        snippets=snippets,
        related_tests=sorted(related_tests)[:15],
    )
