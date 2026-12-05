"""Documentation parsing and existing-feature inventory extraction."""

from __future__ import annotations

import re
from pathlib import Path

from reposmith.intelligence.models import (
    DocSection,
    DocumentationInventory,
    FeatureInventoryItem,
    ModuleSummary,
    PublicApiEntry,
)

_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "into",
        "your",
        "are",
        "was",
        "were",
        "can",
        "use",
        "using",
        "used",
        "when",
        "where",
        "how",
        "what",
        "why",
        "note",
        "see",
        "example",
        "examples",
    }
)


def _extract_keywords(text: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    raw_tokens = re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", spaced)
    seen: list[str] = []
    for tok in raw_tokens:
        for part in tok.lower().split("_"):
            if len(part) >= 3 and part not in _STOPWORDS and part not in seen:
                seen.append(part)
    return seen[:16]


def _parse_markdown_sections(file_path: Path, repo_root: Path) -> list[DocSection]:
    rel = file_path.relative_to(repo_root).as_posix()
    lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    sections: list[DocSection] = []

    for idx, line in enumerate(lines, start=1):
        match = _MD_HEADING_RE.match(line)
        if not match:
            continue
        level = len(match.group(1))
        title = match.group(2).strip().strip("`")
        if not title:
            continue
        summary_lines: list[str] = []
        for lookahead in lines[idx : idx + 6]:
            stripped = lookahead.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("```"):
                if summary_lines:
                    break
                continue
            summary_lines.append(stripped)
            if len(" ".join(summary_lines)) >= 180:
                break
        summary = " ".join(summary_lines)[:200]
        sections.append(
            DocSection(
                file_path=rel,
                title=title,
                level=level,
                start_line=idx,
                keywords=_extract_keywords(f"{title} {summary}"),
                summary=summary,
            )
        )
    return sections


def build_documentation_inventory(
    *,
    repo_root: Path,
    modules: list[ModuleSummary],
    public_api: list[PublicApiEntry],
) -> DocumentationInventory:
    """Parse repository documentation and build an existing-feature inventory."""
    doc_candidates: list[Path] = []
    for root_file in ("README.md", "CHANGES.md", "CHANGELOG.md"):
        p = repo_root / root_file
        if p.is_file():
            doc_candidates.append(p)
    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        for ext in ("*.md", "*.rst"):
            doc_candidates.extend(
                sorted(
                    p
                    for p in docs_dir.rglob(ext)
                    if "_build" not in p.parts and "__pycache__" not in p.parts
                )
            )

    doc_files = sorted({p.relative_to(repo_root).as_posix() for p in doc_candidates})
    sections: list[DocSection] = []
    features: list[FeatureInventoryItem] = []

    for p in doc_candidates:
        rel = p.relative_to(repo_root).as_posix()
        is_changelog = "changes" in p.name.lower() or "changelog" in p.name.lower()
        file_sections = _parse_markdown_sections(p, repo_root)
        sections.extend(file_sections)
        for sec in file_sections:
            if sec.level <= 3:
                features.append(
                    FeatureInventoryItem(
                        name=sec.title,
                        category="changelog" if is_changelog else "documentation",
                        source_type="changelog" if is_changelog else "doc",
                        evidence_path=f"{rel}:{sec.start_line}",
                        summary=sec.summary,
                        keywords=sec.keywords,
                    )
                )

    # Also index public API classes, functions, methods, and parameters from AST
    for entry in public_api:
        features.append(
            FeatureInventoryItem(
                name=entry.short_name,
                category=entry.kind,
                source_type="code",
                evidence_path=f"{entry.defined_in_file}:{entry.start_line}",
                summary=entry.docstring_summary or (entry.signature or ""),
                keywords=_extract_keywords(
                    f"{entry.short_name} {entry.docstring_summary} {entry.signature or ''}"
                ),
            )
        )

    for mod in modules:
        for cls in mod.classes:
            if not cls.is_public:
                continue
            for method in cls.methods:
                if method.name == "__init__":
                    for param in method.signature.parameters:
                        if param.name in {"self", "args", "kwargs"} or param.name.startswith("_"):
                            continue
                        features.append(
                            FeatureInventoryItem(
                                name=f"{cls.name}.{param.name}",
                                category="parameter",
                                source_type="code",
                                evidence_path=f"{cls.file_path}:{method.start_line}",
                                summary=f"Parameter {param.name} on {cls.name}",
                                keywords=_extract_keywords(f"{cls.name} {param.name}"),
                            )
                        )
                elif method.is_public:
                    features.append(
                        FeatureInventoryItem(
                            name=f"{cls.name}.{method.name}",
                            category="method",
                            source_type="code",
                            evidence_path=f"{cls.file_path}:{method.start_line}",
                            summary=method.docstring_summary,
                            keywords=_extract_keywords(
                                f"{cls.name} {method.name} {method.docstring_summary}"
                            ),
                        )
                    )

    return DocumentationInventory(
        doc_files=doc_files,
        sections=sections,
        existing_features=features,
    )
