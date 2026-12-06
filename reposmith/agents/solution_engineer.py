"""SolutionEngineer: implements a frozen TaskSpec inside an isolated Git worktree."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from reposmith.agents.contracts import CodeEditOp, SolutionDraft, SolutionWorkOutput
from reposmith.agents.specification import _render_context_text
from reposmith.agents.worktree_ops import (
    WorktreeOpError,
    apply_code_edits,
    extract_symbol_source_context,
    generate_git_diff,
    sha256_text,
    validate_patch_applies,
)
from reposmith.intelligence.models import ContextBundle
from reposmith.providers import ProviderClient, TokenUsage
from reposmith.sandbox.subprocess_utils import run_hidden
from reposmith.schemas import TaskSpec

_PY_KEYWORDS = frozenset(
    {"class", "def", "self", "return", "import", "from", "None", "True", "False", "Exception"}
)


def assert_patch_preserves_existing_code(patch_text: str) -> None:
    """Reject patches that rewrite existing functions.

    A new Click feature has to be a new method. Editing an existing body breaks
    the upstream suite. Pure insertions have no deleted code lines.
    """
    removed = [
        line[1:]
        for line in patch_text.splitlines()
        if line.startswith("-") and not line.startswith("---")
    ]
    deleted_defs = [
        line.strip()
        for line in removed
        if re.match(r"(async\s+def |def |class )", line.strip())
    ]
    if deleted_defs:
        raise WorktreeOpError(
            "Patch deletes an existing function or class "
            f"({deleted_defs[0]}). Add a new method instead."
        )
    code_removed = [
        line for line in removed if line.strip() and not line.strip().startswith("#")
    ]
    if len(code_removed) > 8:
        raise WorktreeOpError(
            f"Patch deletes {len(code_removed)} existing code lines. "
            "Add a new method or function. Do not modify existing function bodies."
        )


def _extract_file_excerpt(worktree_dir: Path, edits: list[CodeEditOp]) -> str:
    """Return verbatim excerpts from modified/failed target files so retries have exact text."""
    snippets: list[str] = []
    for edit in edits[:2]:
        rel = edit.file_path.replace("\\", "/").lstrip("/")
        fpath = (worktree_dir / rel).resolve()
        if not fpath.is_file():
            continue
        lines = fpath.read_text(encoding="utf-8", errors="ignore").splitlines()
        file_text = "\n".join(lines)
        raw_target = (edit.target or "").strip()
        if raw_target and len(raw_target) >= 8:
            first_line = raw_target.splitlines()[0].strip()
            exact_hits = [i for i, ln in enumerate(lines) if first_line in ln]
            if len(exact_hits) > 1:
                chunks: list[str] = []
                for idx in exact_hits[:3]:
                    s = max(0, idx - 6)
                    e = min(len(lines), idx + 12)
                    chunks.append(f"# lines {s + 1}-{e}\n" + "\n".join(lines[s:e]))
                snippets.append(
                    f"Multiple matches in {rel} (include more surrounding lines for uniqueness):\n"
                    f"```python\n" + "\n...\n".join(chunks) + "\n```"
                )
                continue

        anchor_tokens = [
            tok
            for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", edit.target)
            if tok not in _PY_KEYWORDS and tok in file_text
        ]
        hit_idx = 0
        if anchor_tokens:
            def_hit: int | None = None
            first_hit: int | None = None
            for tok in sorted(anchor_tokens, key=len, reverse=True)[:6]:
                def_prefix = f"def {tok}("
                cls_prefix = f"class {tok}"
                matched_def = next(
                    (
                        i
                        for i, ln in enumerate(lines)
                        if def_prefix in ln or cls_prefix in ln
                    ),
                    None,
                )
                if matched_def is not None:
                    def_hit = matched_def
                    break
                if first_hit is None:
                    first_hit = next(
                        (i for i, ln in enumerate(lines) if tok in ln),
                        None,
                    )
            if def_hit is not None:
                hit_idx = def_hit
            elif first_hit is not None:
                hit_idx = first_hit
        start = max(0, hit_idx - 10)
        end = min(len(lines), start + 80)
        excerpt = "\n".join(lines[start:end])
        snippets.append(
            f"Verbatim excerpt from {rel} (lines {start + 1}-{end}):\n```python\n{excerpt}\n```"
        )
    return "\n\n".join(snippets)


class SolutionEngineer:
    """Implements a feature specification strictly inside an isolated worktree."""

    def __init__(self, client: ProviderClient) -> None:
        self.client = client

    def implement(
        self,
        *,
        spec: TaskSpec,
        context_bundle: ContextBundle,
        worktree_dir: Path,
        python_exe: Path,
        diagnostic_feedback: str | None = None,
        target_symbols: list[str] | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> SolutionWorkOutput:
        target_files = list(
            dict.fromkeys(
                s.file_path.replace("\\", "/")
                for s in context_bundle.snippets
                if s.file_path.replace("\\", "/").startswith("src/")
            )
        )
        ast_ctx = (
            extract_symbol_source_context(
                worktree_dir,
                target_files,
                target_symbols or [],
                max_chars=6_000,
            )
            if target_files
            else ""
        )
        bundle_text = _render_context_text(context_bundle, max_chars=8_000)
        context_text = f"{ast_ctx}\n\n{bundle_text}".strip() if ast_ctx else bundle_text
        feedback_section = (
            f"\nPrevious verification feedback (fix your implementation):\n"
            f"{diagnostic_feedback[:3500]}\n"
            if diagnostic_feedback
            else ""
        )

        system_prompt = (
            "You are SolutionEngineer. Implement the requested feature cleanly in the repository.\n"
            "Rules:\n"
            "1. Only edit files under `src/` (never touch `tests/`).\n"
            "2. ADD a new method or function. Do not replace, delete, or rewrite any existing "
            "function body or signature. Existing tests must pass when the new API is not called.\n"
            "3. Use `insert_method` with `symbol` set to the existing class name, or "
            "`append_module` for a new top-level function. Do not use `replace_symbol` or "
            "`replace` on an existing function.\n"
            "4. The new method must be deterministic and must not read the network, the clock, "
            "or the terminal width.\n"
            "5. Keep the addition small enough that the diff contains no deleted code lines."
        )
        base_prompt = (
            f"Frozen Specification ({spec.title}):\n{spec.instruction_md}\n\n"
            f"Acceptance Criteria:\n"
            + "\n".join(f"- {c}" for c in spec.acceptance_criteria)
            + "\n\nConstraints:\n"
            + ("\n".join(f"- {c}" for c in spec.constraints) or "- None")
            + f"{feedback_section}\n\nRelevant Source Context:\n{context_text}"
        )

        total_usage = TokenUsage()
        prompt = base_prompt

        for attempt in range(1, 3):
            result = self.client.generate_structured(
                role="solution_engineer",
                system_prompt=system_prompt,
                user_prompt=prompt,
                response_model=SolutionDraft,
                temperature=0.15,
                max_output_tokens=6144,
                use_cache=(attempt == 1),
            )
            total_usage = TokenUsage(
                prompt_tokens=total_usage.prompt_tokens + result.usage.prompt_tokens,
                completion_tokens=total_usage.completion_tokens + result.usage.completion_tokens,
                total_tokens=total_usage.total_tokens + result.usage.total_tokens,
            )

            # Reset worktree before applying edits
            run_hidden(["git", "checkout", "--", "."], cwd=worktree_dir)
            run_hidden(["git", "clean", "-fd"], cwd=worktree_dir)

            try:
                blocked = [
                    edit.action
                    for edit in result.parsed.edits
                    if edit.action in {"replace", "replace_symbol"}
                ]
                if blocked:
                    raise WorktreeOpError(
                        "Edits used "
                        + ", ".join(blocked)
                        + ". Use insert_method (symbol = existing class) or append_module "
                        "for a new function. Do not replace an existing function."
                    )
                modified = apply_code_edits(
                    worktree_dir,
                    result.parsed.edits,
                    allowed_prefixes=("src/",),
                )
                for rel in modified:
                    compile_proc = run_hidden(
                        [str(python_exe), "-B", "-m", "py_compile", str(worktree_dir / rel)]
                    )
                    if compile_proc.returncode != 0:
                        detail = compile_proc.stderr or compile_proc.stdout
                        raise WorktreeOpError(f"py_compile failed on {rel}: {detail}")
                patch_text = generate_git_diff(worktree_dir)
                if not patch_text.strip():
                    raise WorktreeOpError("Generated edits produced an empty git diff.")
                assert_patch_preserves_existing_code(patch_text)
                run_hidden(["git", "checkout", "--", "."], cwd=worktree_dir)
                run_hidden(["git", "clean", "-fd"], cwd=worktree_dir)
                validate_patch_applies(worktree_dir, patch_text)
                if progress_callback is not None:
                    progress_callback(
                        f"[patch] {spec.task_id}: AST/compile/patch check OK on {modified}"
                    )
                return SolutionWorkOutput(
                    summary=result.parsed.summary,
                    modified_files=modified,
                    patch_text=patch_text,
                    patch_hash=sha256_text(patch_text),
                    usage=total_usage,
                )
            except WorktreeOpError as exc:
                run_hidden(["git", "checkout", "--", "."], cwd=worktree_dir)
                run_hidden(["git", "clean", "-fd"], cwd=worktree_dir)
                excerpt = _extract_file_excerpt(worktree_dir, result.parsed.edits)
                if attempt >= 2:
                    raise WorktreeOpError(
                        f"{exc}\n\nCopy `target` verbatim from:\n{excerpt[:2500]}"
                    ) from exc
                prompt = (
                    f"{base_prompt}\n\n"
                    f"Your previous edits failed to apply/compile: {exc}\n"
                    "IMPORTANT: Copy `target` VERBATIM (no line numbers!) from this file excerpt:\n"
                    f"{excerpt}\n\n"
                    "Provide corrected CodeEditOp entries with exact unique `target` strings."
                )

        raise WorktreeOpError("SolutionEngineer exhausted attempts.")
