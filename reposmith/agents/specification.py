"""SpecificationAgent: produces implementation-neutral frozen TaskSpec contracts."""

from __future__ import annotations

import hashlib

from reposmith.agents.contracts import ArchitectProposal, SpecAuthorOutput
from reposmith.intelligence.models import ContextBundle
from reposmith.providers import LLMResult, ProviderClient
from reposmith.schemas import TaskSpec


def _render_context_text(bundle: ContextBundle, max_chars: int = 9000) -> str:
    parts: list[str] = []
    used = 0
    for snip in bundle.snippets:
        header = f"### {snip.file_path}:{snip.start_line}-{snip.end_line} [{snip.symbol_name}]"
        block = f"{header}\n{snip.content}\n"
        if used + len(block) > max_chars and parts:
            break
        parts.append(block[: max_chars - used])
        used += len(block)
    return "\n".join(parts)


class SpecificationAgent:
    """Authors clear, implementation-neutral requirements and freezes TaskSpec."""

    def __init__(self, client: ProviderClient) -> None:
        self.client = client

    def specify(
        self,
        *,
        task_id: str,
        version: int,
        proposal: ArchitectProposal,
        context_bundle: ContextBundle,
        diagnostic_feedback: str | None = None,
    ) -> tuple[TaskSpec, SpecAuthorOutput, LLMResult[SpecAuthorOutput]]:
        context_text = _render_context_text(context_bundle)
        feedback_block = (
            f"\nPrevious validation feedback to clarify in spec:\n{diagnostic_feedback}\n"
            if diagnostic_feedback
            else ""
        )

        system_prompt = (
            "You are SpecificationAgent. Write a crisp, unambiguous, implementation-neutral "
            "feature specification (`instruction_md`) for an AI software engineer.\n"
            "Rules:\n"
            "1. Specify exact public API names, parameter names, types, defaults, return values, "
            "exact dictionary keys (if returning a dict/JSON), exceptions, and edge cases so "
            "independent solution and test authors implement and assert the exact same contract.\n"
            "2. Do NOT prescribe internal private helper names or paste implementation code.\n"
            "3. State backward-compatibility guarantees for existing behavior.\n"
            "4. Produce a lowercase hyphenated `slug` (3-60 chars, `[a-z0-9-]`)."
        )
        user_prompt = (
            f"Proposal: {proposal.title}\n"
            f"Summary: {proposal.feature_summary}\n"
            f"Target module/symbols: {proposal.target_module} / {proposal.target_symbols}\n"
            f"Proposed public identifiers: {proposal.proposed_identifiers}\n"
            f"{feedback_block}\n"
            f"Relevant Pristine Repository Context:\n{context_text}\n"
        )

        result = self.client.generate_structured(
            role="specification_agent",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=SpecAuthorOutput,
            temperature=0.2,
            max_output_tokens=4096,
        )
        draft = result.parsed
        freeze_payload = "\n".join(
            [
                draft.title,
                draft.instruction_md,
                *draft.acceptance_criteria,
                *draft.constraints,
            ]
        )
        frozen_hash = hashlib.sha256(freeze_payload.encode("utf-8")).hexdigest()
        spec = TaskSpec(
            task_id=task_id,
            version=version,
            title=draft.title,
            instruction_md=draft.instruction_md,
            acceptance_criteria=draft.acceptance_criteria,
            constraints=draft.constraints,
            frozen_hash=frozen_hash,
        )
        return spec, draft, result
