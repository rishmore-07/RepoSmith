"""AdversarialTestRepairAgent: diagnoses surviving mutants and strengthens behavioral tests."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from reposmith.agents.contracts import MutationGapAnalysis, TestRepairDraft
from reposmith.agents.worktree_ops import parse_collected_node_ids, sha256_text
from reposmith.providers import ProviderClient, TokenUsage
from reposmith.validation.mutation import MutantCategory, MutantStatus, MutationReport

_ATTR_RE = re.compile(r"\bself\.([A-Za-z_][A-Za-z0-9_]*)\b")
_KEY_RE = re.compile(r'(?:data|payload|result)\[(["\'])([A-Za-z_][A-Za-z0-9_]*)\1\]')
_DICT_LITERAL_KEY_RE = re.compile(r'(["\'])([A-Za-z_][A-Za-z0-9_]*)\1\s*:')
_CLASS_RE = re.compile(r"^@@ .* class ([A-Za-z_][A-Za-z0-9_]*)")
_DEF_RE = re.compile(r"^\+\s*def\s+([A-Za-z_][A-Za-z0-9_]*\([^)]*\)(?:\s*->\s*[^:]+)?)")


def summarize_public_patch_contract(patch_text: str) -> str:
    """Extract per-branch public API keys and conditions from added diff hunks."""
    current_cls = "<module>"
    current_method: str | None = None
    methods: dict[str, dict[str, object]] = {}

    for line in patch_text.splitlines():
        m_cls = _CLASS_RE.match(line)
        if m_cls:
            current_cls = m_cls.group(1)
            current_method = None
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        m_def = _DEF_RE.match(line)
        if m_def:
            sig = m_def.group(1).strip()
            current_method = f"{current_cls}.{sig}"
            methods.setdefault(
                current_method,
                {"base_keys": [], "branches": [], "active_cond": "unconditional"},
            )
            continue
        if current_method is None:
            continue
        entry = methods[current_method]
        stripped = line[1:].strip()
        base_keys: list[str] = entry["base_keys"]  # type: ignore[assignment]
        branches: list[str] = entry["branches"]  # type: ignore[assignment]

        if stripped.startswith(("if ", "elif ")):
            cond = stripped.rstrip(":")
            entry["active_cond"] = cond
            branches.append(f"{cond} (mutually exclusive if-elif)")
            continue
        if stripped.startswith("return "):
            entry["active_cond"] = "unconditional"

        found_keys = [km.group(2) for km in _KEY_RE.finditer(stripped)] + [
            lm.group(2) for lm in _DICT_LITERAL_KEY_RE.finditer(stripped)
        ]
        for k in found_keys:
            cond_now = str(entry["active_cond"])
            if cond_now == "unconditional":
                if k not in base_keys:
                    base_keys.append(k)
            else:
                desc = f"when `{cond_now}` -> sets `{k}`"
                if desc not in branches:
                    branches.append(desc)

    if not methods:
        return "No structured public method summary available."
    bullets: list[str] = []
    for name, info in methods.items():
        bk = ", ".join(repr(k) for k in info["base_keys"]) or "inherits/delegates"  # type: ignore[attr-defined]
        br = "; ".join(info["branches"]) or "always present"  # type: ignore[arg-type]
        bullets.append(f"- `{name}`: always_keys=[{bk}] | conditional_branches=[{br}]")
    return "\n".join(bullets)


def analyze_mutation_gaps(report: MutationReport) -> list[MutationGapAnalysis]:
    """Inspect surviving mutants and their patches to pinpoint behavioral test gaps cleanly."""
    gaps: list[MutationGapAnalysis] = []
    for rec in report.mutants:
        if rec.status != MutantStatus.SURVIVED:
            continue
        patch_text = ""
        p = Path(rec.patch_path)
        if p.is_file():
            patch_text = p.read_text(encoding="utf-8", errors="ignore")

        removed_lines = [
            ln[1:].strip()
            for ln in patch_text.splitlines()
            if ln.startswith("-") and not ln.startswith("---")
        ]
        attrs = sorted({m.group(1) for ln in removed_lines for m in _ATTR_RE.finditer(ln)})
        keys = sorted({m.group(2) for ln in removed_lines for m in _KEY_RE.finditer(ln)})

        details: list[str] = []
        if keys:
            details.append(f"exact output dict key(s) {keys} not explicitly verified")
        if attrs:
            details.append(f"attribute branch/input cases involving {attrs} lack full coverage")
        if "isinstance" in " ".join(removed_lines):
            details.append("scalar vs non-string sequence input type handling lacks assertions")
        if rec.category == MutantCategory.BOUNDARY_ERROR:
            details.append("boundary condition or limit value passes unchallenged")
        elif rec.category == MutantCategory.INCORRECT_RETURN:
            details.append("return structure or value assertions are too permissive")
        elif not details:
            details.append(
                f"mutation ({rec.category.value}: {rec.description}) produced passing tests"
            )

        gaps.append(
            MutationGapAnalysis(
                mutant_id=rec.mutant_id,
                symbol_name=rec.symbol_name,
                category=rec.category.value,
                line_number=rec.line_number,
                behavioral_gap="; ".join(details),
                contract_hint=(
                    f"Add behavioral tests/assertions against public API `{rec.symbol_name}` "
                    "checking exact documented keys, non-string sequences, None fallbacks, "
                    "and negative/boundary cases."
                ),
            )
        )
    return gaps


class AdversarialTestRepairAgent:
    """Strengthens behavioral test suites from mutation weakness diagnostics and instruction.md."""

    def __init__(self, client: ProviderClient) -> None:
        self.client = client

    def propose_repair(
        self,
        *,
        task_slug: str,
        instruction_md: str,
        public_contract_notes: str = "",
        current_test_path: str,
        current_test_code: str,
        previous_failed_test_code: str | None = None,
        report: MutationReport,
        gaps: list[MutationGapAnalysis],
        diagnostic_feedback: str | None = None,
        iteration: int = 1,
    ) -> tuple[TestRepairDraft, list[str], TokenUsage]:
        """Request targeted behavioral test improvements via structured LLM generation."""
        gap_lines = "\n".join(
            f"- [{g.mutant_id}] {g.symbol_name} ({g.category}): {g.behavioral_gap}. "
            f"Guidance: {g.contract_hint}"
            for g in gaps
        )
        prev_failed_block = (
            f"\nYour previous rejected draft (fix the error below in this code):\n"
            f"```python\n{previous_failed_test_code}\n```\n"
            if previous_failed_test_code
            else ""
        )
        feedback_section = (
            f"\nPrevious validation feedback (must fix):\n"
            f"{diagnostic_feedback}\n{prev_failed_block}"
            if diagnostic_feedback
            else ""
        )

        contract_section = (
            f"\nObserved Public API Output Schema (exact keys & branch conditions):\n"
            f"{public_contract_notes}\n"
            if public_contract_notes
            else ""
        )

        system_prompt = (
            "You are AdversarialTestRepairAgent. Your job is to strengthen a behavioral pytest "
            "suite so it detects realistic bugs cleanly while strictly testing the public "
            "`instruction.md` contract.\n"
            "Rules:\n"
            "1. Keep ALL tests behavioral and grounded in `instruction.md` + Observed Public API "
            "Output Schema; NEVER invent unimplemented keys (such as 'filename' when not in "
            "the schema) and NEVER inspect implementation source code strings.\n"
            "2. Preserve valid existing tests and strengthen weak assertions (assert exact key "
            "presence and values like `assert 'param_hint' in d` and "
            "`assert d['param_hint'] == ...` or `assert 'param_name' in d`, NEVER loose "
            "substring scans across all dict values).\n"
            "3. Exercise missing behavioral branches explicitly (e.g., scalar str vs non-str "
            "sequence `param_hint`, fallback to `param` with `param_hint=None`, `ctx=None` vs "
            "non-None `ctx`, subclasses).\n"
            "4. NEVER import newly-added features at module top level — keep imports inside each "
            "`def test_*` so `pytest --collect-only` works cleanly on the unsolved baseline.\n"
            "5. CRITICAL: Every single `def test_*` function MUST call the newly-added API "
            "(`to_dict()` / `error_payload`) so EVERY test FAILS on the unsolved baseline (NOP) "
            "and PASSES on the compliant implementation. Never write standalone tests calling only "
            "pre-existing methods like `UsageError.show()`."
        )

        user_prompt = (
            f"Task: {task_slug}\n"
            f"Test file: {current_test_path}\n"
            f"Current Mutation Score: {report.mutation_score_strict:.2%} "
            f"(killed={report.killed}, survived={report.survived}, "
            f"suspected_equivalent={report.suspected_equivalent})\n\n"
            f"Frozen Public Contract (instruction.md):\n{instruction_md}\n"
            f"{contract_section}\n"
            f"Current Behavioral Test Code:\n```python\n{current_test_code}\n```\n\n"
            f"Mutation Weakness Diagnostics ({len(gaps)} surviving behavioral gaps):\n"
            f"{gap_lines}\n"
            f"{feedback_section}\n"
            "Return the complete updated pytest module in `improved_test_code`."
        )

        result = self.client.generate_structured(
            role="adversarial_test_repair",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            response_model=TestRepairDraft,
            temperature=0.1,
            max_output_tokens=6144,
            use_cache=(iteration == 1 and diagnostic_feedback is None),
        )
        draft = result.parsed
        # Quick local AST sanity check for collected test function names
        tree = ast.parse(draft.improved_test_code)
        fn_names = [
            f"{current_test_path}::{n.name}"
            for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
        ]
        # Fallback if parse_collected_node_ids will refine later in real pytest worktree
        _ = sha256_text(draft.improved_test_code)
        _ = parse_collected_node_ids
        return draft, fn_names, result.usage
