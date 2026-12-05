"""Semantic and structural diversity checks across task proposals."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from reposmith.agents.contracts import ArchitectProposal

_DIFF_FILE_RE = re.compile(r"^\+\+\+\s+b/(.+)$")
_HUNK_OLD_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "add",
        "new",
        "support",
        "feature",
        "click",
        "allow",
        "enable",
        "with",
        "from",
        "into",
        "that",
        "this",
        "for",
        "and",
        "the",
    }
)


def _tokens(text: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    out: set[str] = set()
    for raw in re.findall(r"[A-Za-z][A-Za-z0-9_]{2,}", spaced):
        for part in raw.lower().split("_"):
            if len(part) >= 3 and part not in _STOPWORDS:
                out.add(part)
    return out


class DiversityCheckResult(BaseModel):
    """Result of comparing a candidate against already-selected proposals."""

    is_diverse: bool
    max_similarity: float = Field(ge=0.0, le=1.0)
    overlapping_with: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


def check_candidate_diversity(
    proposal: ArchitectProposal,
    existing: list[ArchitectProposal],
    *,
    similarity_threshold: float = 0.45,
) -> DiversityCheckResult:
    """Ensure a candidate differs meaningfully in component, symbols, and behavior."""
    if not existing:
        return DiversityCheckResult(
            is_diverse=True,
            max_similarity=0.0,
            reasons=["First candidate in selection set."],
        )

    prop_tokens = _tokens(
        f"{proposal.title} {proposal.feature_summary} {' '.join(proposal.proposed_identifiers)}"
    )
    prop_syms = {(proposal.target_module, s) for s in proposal.target_symbols}

    max_sim = 0.0
    overlapping: list[str] = []
    reasons: list[str] = []

    for other in existing:
        other_tokens = _tokens(
            f"{other.title} {other.feature_summary} {' '.join(other.proposed_identifiers)}"
        )
        union = prop_tokens | other_tokens
        jaccard = len(prop_tokens & other_tokens) / len(union) if union else 0.0
        max_sim = max(max_sim, jaccard)

        other_syms = {(other.target_module, s) for s in other.target_symbols}
        same_target = bool(prop_syms & other_syms) and (
            proposal.target_component == other.target_component
        )
        if jaccard >= similarity_threshold or (same_target and jaccard >= 0.25):
            overlapping.append(other.candidate_id)
            reasons.append(
                f"Too similar to {other.candidate_id} ({other.title!r}, "
                f"jaccard={jaccard:.2f}, same_target={same_target})"
            )

    return DiversityCheckResult(
        is_diverse=len(overlapping) == 0,
        max_similarity=round(max_sim, 3),
        overlapping_with=overlapping,
        reasons=reasons or ["Distinct component/behavioral surface."],
    )


class PatchDisjointnessResult(BaseModel):
    """Verifies task patches apply independently without hunk conflicts."""

    is_disjoint: bool
    files_by_task: dict[str, list[str]] = Field(default_factory=dict)
    shared_files: list[str] = Field(default_factory=list)
    overlapping_hunks: list[str] = Field(default_factory=list)


def _extract_patch_ranges(patch_text: str) -> dict[str, list[tuple[int, int]]]:
    ranges: dict[str, list[tuple[int, int]]] = {}
    current_file: str | None = None
    for line in patch_text.splitlines():
        m_file = _DIFF_FILE_RE.match(line)
        if m_file:
            rel = m_file.group(1).strip()
            current_file = None if rel == "/dev/null" else rel
            if current_file is not None:
                ranges.setdefault(current_file, [])
            continue
        m_hunk = _HUNK_OLD_RE.match(line)
        if m_hunk and current_file is not None:
            start = int(m_hunk.group(1))
            count = int(m_hunk.group(2) or "1")
            end = start + max(count, 1) - 1
            ranges[current_file].append((start, end))
    return ranges


def check_patch_disjointness(patches_by_task: dict[str, str]) -> PatchDisjointnessResult:
    """Check whether task patches touch independent modules or disjoint non-conflicting hunks."""
    files_by_task: dict[str, list[str]] = {}
    ranges_by_task: dict[str, dict[str, list[tuple[int, int]]]] = {}
    for slug, patch_text in sorted(patches_by_task.items()):
        r = _extract_patch_ranges(patch_text)
        ranges_by_task[slug] = r
        files_by_task[slug] = sorted(r.keys())

    shared_files: set[str] = set()
    overlapping_hunks: list[str] = []
    slugs = sorted(patches_by_task.keys())
    for i, s1 in enumerate(slugs):
        for s2 in slugs[i + 1 :]:
            common = set(ranges_by_task[s1]) & set(ranges_by_task[s2])
            for fname in sorted(common):
                shared_files.add(fname)
                for a1, a2 in ranges_by_task[s1][fname]:
                    for b1, b2 in ranges_by_task[s2][fname]:
                        if a1 <= b2 and b1 <= a2:
                            overlapping_hunks.append(
                                f"{s1} vs {s2} on {fname} lines {a1}-{a2} vs {b1}-{b2}"
                            )
    return PatchDisjointnessResult(
        is_disjoint=len(overlapping_hunks) == 0,
        files_by_task=files_by_task,
        shared_files=sorted(shared_files),
        overlapping_hunks=overlapping_hunks,
    )
