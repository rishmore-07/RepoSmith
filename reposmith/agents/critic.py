"""NoveltyCritic: rejects duplicates, existing features, bug fixes, and unsafe tasks."""

from __future__ import annotations

import re

from reposmith.agents.contracts import ArchitectProposal, CriticDecision
from reposmith.intelligence import NoveltyStatus, RepoKnowledgeGraph, check_feature_novelty
from reposmith.providers import LLMResult, ProviderClient

_BUGFIX_RE = re.compile(
    r"\b(fix\s+bug|bug\s*fix|regression|crash\s+when|typo|security\s+exploit|vulnerability)\b",
    re.IGNORECASE,
)
_UNSAFE_RE = re.compile(
    r"\b(http://|https://|api[_\s]?key|credential|password\s+leak|shell\s+injection)\b",
    re.IGNORECASE,
)


class NoveltyCritic:
    """Combines deterministic AST/doc novelty checks with LLM semantic validation."""

    def __init__(self, client: ProviderClient) -> None:
        self.client = client

    def evaluate(
        self,
        *,
        proposal: ArchitectProposal,
        graph: RepoKnowledgeGraph,
    ) -> tuple[CriticDecision, LLMResult[CriticDecision] | None]:
        combined = f"{proposal.title} {proposal.feature_summary} {proposal.rationale}"
        if _BUGFIX_RE.search(combined):
            return (
                CriticDecision(
                    candidate_id=proposal.candidate_id,
                    accepted=False,
                    is_new_feature=False,
                    is_bug_fix=True,
                    novelty_status=NoveltyStatus.ALREADY_EXISTS,
                    rejection_reason=(
                        "Out of scope: appears to be a bug fix rather than a new feature."
                    ),
                ),
                None,
            )
        if _UNSAFE_RE.search(combined):
            return (
                CriticDecision(
                    candidate_id=proposal.candidate_id,
                    accepted=False,
                    is_new_feature=False,
                    is_bug_fix=False,
                    novelty_status=NoveltyStatus.ALREADY_EXISTS,
                    rejection_reason=(
                        "Out of scope: references network endpoints, credentials, or exploits."
                    ),
                ),
                None,
            )

        det_novelty = check_feature_novelty(
            title=proposal.title,
            summary=proposal.feature_summary,
            proposed_identifiers=proposal.proposed_identifiers,
            anchor_symbols=proposal.target_symbols,
            modules=graph.modules,
            public_api=graph.public_api,
            documentation=graph.documentation,
            test_mapping=graph.test_mapping,
        )
        if det_novelty.status == NoveltyStatus.NOVEL and det_novelty.is_novel:
            return (
                CriticDecision(
                    candidate_id=proposal.candidate_id,
                    accepted=True,
                    is_new_feature=True,
                    is_bug_fix=False,
                    novelty_status=det_novelty.status,
                    notes=(
                        "Deterministic novelty check found no existing symbol, doc, or test "
                        "overlap, so no second model call was made."
                    ),
                ),
                None,
            )

        if det_novelty.status == NoveltyStatus.ALREADY_EXISTS:
            return (
                CriticDecision(
                    candidate_id=proposal.candidate_id,
                    accepted=False,
                    is_new_feature=False,
                    is_bug_fix=False,
                    novelty_status=det_novelty.status,
                    rejection_reason=(
                        f"Already exists in codebase/docs: {'; '.join(det_novelty.reasons)}"
                    ),
                    notes="; ".join(det_novelty.matched_symbols[:4] + det_novelty.matched_docs[:4]),
                ),
                None,
            )

        system_prompt = (
            "You are NoveltyCritic for Track 1 coding benchmarks. "
            "Decide if the proposed task is a genuine, realistic, self-contained NEW FEATURE "
            "that does NOT already exist in the repository and is NOT a bug fix."
        )
        user_prompt = (
            f"Candidate ID: {proposal.candidate_id}\n"
            f"Title: {proposal.title}\n"
            f"Summary: {proposal.feature_summary}\n"
            f"Target: {proposal.target_module} ({proposal.target_symbols})\n"
            f"Proposed identifiers: {proposal.proposed_identifiers}\n"
            f"Deterministic Novelty Check: status={det_novelty.status.value}, "
            f"overlap={det_novelty.overlap_score}, "
            f"matched_symbols={det_novelty.matched_symbols}, "
            f"matched_docs={det_novelty.matched_docs}, "
            f"reasons={det_novelty.reasons}\n\n"
            "Return your CriticDecision. Reject if it duplicates existing functionality, "
            "is a bug fix, or is too vague to specify cleanly."
        )
        result = self.client.generate_structured(
            role="novelty_critic",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=CriticDecision,
            temperature=0.1,
            max_output_tokens=2048,
        )
        decision = result.parsed
        if decision.is_bug_fix or not decision.is_new_feature:
            decision = decision.model_copy(update={"accepted": False})
        return decision, result
