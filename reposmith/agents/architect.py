"""TaskArchitect: proposes realistic, diverse new-feature task candidates."""

from __future__ import annotations

from reposmith.agents.contracts import AnalystReport, ArchitectPoolOutput, ArchitectProposal
from reposmith.intelligence.models import RepoKnowledgeGraph
from reposmith.providers import LLMResult, ProviderClient
from reposmith.schemas import Candidate


class TaskArchitect:
    """Logical agent that transforms grounded repository intelligence into feature proposals."""

    def __init__(self, client: ProviderClient) -> None:
        self.client = client

    def propose_pool(
        self,
        *,
        graph: RepoKnowledgeGraph,
        report: AnalystReport,
        pool_size: int = 6,
        avoid_titles: list[str] | None = None,
    ) -> tuple[list[Candidate], list[ArchitectProposal], LLMResult[ArchitectPoolOutput]]:
        opp_lines = "\n".join(
            f"- [{o.opportunity_id}] component={o.target_component}, module={o.target_module}, "
            f"symbols={o.target_symbols}, kind={o.extension_kind}, seed={o.title}"
            for o in report.opportunities[:10]
        )
        comp_lines = "\n".join(f"- {s}" for s in report.component_summaries)
        avoid_text = "\n".join(f"- {t}" for t in (avoid_titles or [])) or "None"
        module_names = sorted({m.module_name for m in graph.modules})
        is_click = report.package_name == "click" or any(
            name == "click" or name.startswith("click.") for name in module_names
        )
        if is_click:
            diversity_rule = (
                "4. Ensure strong diversity across DIFFERENT Click modules, components, and "
                "capabilities (e.g., Context/Command/Group behavior in click.core, argument/option "
                "splitting/parsing in click.parser, formatting/wrapping in click.formatting, "
                "progress/"
                "confirm/echo helpers in click.termui, shell completion filtering in "
                "click.shell_completion, decorator flags in click.decorators, file/atomic/stream "
                "utilities in click.utils — vary mechanisms and avoid cosmetic clones of existing "
                "tasks).\n"
            )
        else:
            listed = ", ".join(module_names[:12]) or report.package_name
            diversity_rule = (
                "4. Ensure strong diversity across DIFFERENT modules of this repository "
                f"({listed}). Vary mechanisms and avoid cosmetic clones of existing tasks.\n"
            )

        system_prompt = (
            "You are TaskArchitect for an automated software benchmark factory. "
            "Propose realistic, self-contained NEW FEATURE tasks for the target Python repository. "
            "Rules:\n"
            "1. Only NEW features or behavioral extensions — NEVER bug fixes.\n"
            "2. Every proposal must target real modules and symbols listed in the repository map.\n"
            "3. Features must be deterministic, testable offline with pytest, and require NO "
            "network or secrets.\n"
            f"{diversity_rule}"
            "5. Keep scope focused so a clean implementation and behavioral tests are practical.\n"
            "6. target_symbols must be existing symbols you will extend. proposed_identifiers "
            "must be NEW names that do not already exist in the repository.\n"
            "7. Each feature is a new method or function that current code does not call. "
            "Do not propose changes to an existing method's signature, return value, or "
            "default path. Put each proposal on a different module.\n"
            "8. The new method must return JSON-serializable values only (str, int, float, "
            "bool, None, list, dict). Do not propose terminal rendering, progress bars, or "
            "hooks that run during existing command execution."
        )
        user_prompt = (
            f"Repository: {report.snapshot.upstream_url} @ {report.snapshot.base_commit}\n"
            f"Package: {report.package_name}\n\n"
            f"Architectural Components:\n{comp_lines}\n\n"
            f"Grounded Extension Hotspots:\n{opp_lines}\n\n"
            f"Already explored / avoid duplicating:\n{avoid_text}\n\n"
            f"Generate exactly {pool_size} distinct, concrete feature proposals "
            "(candidate_id like 'cand-01', 'cand-02', ...). Use valid existing module names "
            "and symbols from the map above."
        )

        result = self.client.generate_structured(
            role="task_architect",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=ArchitectPoolOutput,
            temperature=0.35,
            max_output_tokens=4096,
        )

        known_modules = {m.module_name for m in graph.modules}
        candidates: list[Candidate] = []
        valid_proposals: list[ArchitectProposal] = []
        for prop in result.parsed.proposals:
            if prop.target_module not in known_modules:
                # Reject hallucinated modules immediately
                candidates.append(
                    Candidate(
                        candidate_id=prop.candidate_id,
                        title=prop.title,
                        feature_summary=prop.feature_summary,
                        affected_symbols=prop.target_symbols,
                        novelty_evidence=f"Target module {prop.target_module!r} not in AST map",
                        accepted=False,
                        rejection_reason=f"Unknown target module: {prop.target_module}",
                    )
                )
                continue
            valid_proposals.append(prop)
            candidates.append(
                Candidate(
                    candidate_id=prop.candidate_id,
                    title=prop.title,
                    feature_summary=prop.feature_summary,
                    affected_symbols=[f"{prop.target_module}.{s}" for s in prop.target_symbols],
                    novelty_evidence=prop.rationale,
                    accepted=False,
                )
            )

        return candidates, valid_proposals, result
