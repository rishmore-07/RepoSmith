"""IndependentTestEngineer: writes behavioral tests from frozen spec only (no solution access)."""

from __future__ import annotations

from pathlib import Path

from reposmith.agents.contracts import (
    CodeEditOp,
    TestAuthorContext,
    TestDraft,
    TestWorkOutput,
)
from reposmith.agents.specification import _render_context_text
from reposmith.agents.worktree_ops import (
    WorktreeOpError,
    apply_code_edits,
    parse_collected_node_ids,
    run_pytest_in_worktree,
    sha256_text,
)
from reposmith.providers import ProviderClient, TokenUsage
from reposmith.sandbox.subprocess_utils import run_hidden
from reposmith.validation.test_quality import tautological_assert_messages


class IndependentTestEngineer:
    """Creates independent behavioral tests using ONLY pristine code and frozen TaskSpec."""

    def __init__(self, client: ProviderClient) -> None:
        self.client = client

    def author_tests(
        self,
        *,
        author_ctx: TestAuthorContext,
        slug: str,
        worktree_dir: Path,
        python_exe: Path,
    ) -> TestWorkOutput:
        # Structural isolation check: author_ctx is strictly TestAuthorContext
        context_text = _render_context_text(author_ctx.context_bundle, max_chars=9_500)
        prev_block = (
            f"\nYour previous test file (remove/fix any test that passed on baseline):\n"
            f"```python\n{author_ctx.previous_test_code}\n```\n"
            if author_ctx.previous_test_code
            else ""
        )
        feedback_block = (
            f"\nPrevious test-harness feedback (no solution details):\n"
            f"{author_ctx.diagnostic_feedback}\n{prev_block}"
            if author_ctx.diagnostic_feedback
            else ""
        )
        expected_rel_path = f"tests/test_feature_{slug.replace('-', '_')}.py"

        system_prompt = (
            "You are IndependentTestEngineer. Write comprehensive pytest behavioral tests "
            "strictly from the frozen specification.\n"
            "Rules:\n"
            "1. You have NEVER seen the reference solution; test public behavior and edge cases "
            "specified in `instruction_md` and `acceptance_criteria` only.\n"
            "2. Place all tests in a single new pytest file at the requested `test_file_path`.\n"
            "3. NEVER import newly-added classes/functions at module top level (import new symbols "
            "inside each `def test_*` function) so `pytest --collect-only` succeeds on the "
            "pristine base commit.\n"
            "4. CRITICAL: EVERY single `def test_*` function you write goes into "
            "`fail_to_pass.json` and MUST FAIL on the pristine base commit while PASSING once "
            "the feature is implemented. NEVER write a `test_backward_compatibility*` test or "
            "any standalone 'default / no-hook / fallback-unchanged' test that passes on the "
            "pristine base commit (check default behavior inside a test that also verifies "
            "the new API!).\n"
            "5. Every assertion must be a single exact comparison (`==`, `is`, `isinstance`, "
            "or `pytest.raises`). Never write `assert cond or other_cond`. Unicode escapes "
            "are real characters: `'\\u003c'` is `'<'`.\n"
            "6. Call only concrete public classes. Never instantiate an abstract base, "
            "and never pass constructor keywords that are not in the pristine signature "
            "unless the frozen specification explicitly adds that parameter. "
            "Do not assert terminal width, color, or other environment-dependent numbers.\n"
            "7. Call the new function or method directly. Do not drive it through CliRunner "
            "and do not call APIs marked deprecated.\n"
            "8. Do not depend on external pytest fixtures. Import the package under test "
            "inside each test function and call its public API directly."
        )
        base_prompt = (
            f"Target test file path: {expected_rel_path}\n"
            f"Frozen Specification ({author_ctx.spec.title}):\n{author_ctx.spec.instruction_md}\n\n"
            f"Acceptance Criteria:\n"
            + "\n".join(f"- {c}" for c in author_ctx.spec.acceptance_criteria)
            + f"{feedback_block}\n\n"
            f"Existing Test Style Reference:\n{author_ctx.existing_test_style_sample}\n\n"
            f"Pristine Public API Context:\n{context_text}"
        )

        total_usage = TokenUsage()
        prompt = base_prompt

        for attempt in range(1, 3):
            result = self.client.generate_structured(
                role="independent_test_engineer",
                system_prompt=system_prompt,
                user_prompt=prompt,
                response_model=TestDraft,
                temperature=0.15,
                max_output_tokens=6144,
                use_cache=(attempt == 1 and author_ctx.diagnostic_feedback is None),
            )
            total_usage = TokenUsage(
                prompt_tokens=total_usage.prompt_tokens + result.usage.prompt_tokens,
                completion_tokens=total_usage.completion_tokens + result.usage.completion_tokens,
                total_tokens=total_usage.total_tokens + result.usage.total_tokens,
            )

            test_rel = result.parsed.test_file_path.replace("\\", "/").lstrip("/")
            if not test_rel.startswith("tests/test_") or not test_rel.endswith(".py"):
                test_rel = expected_rel_path

            run_hidden(["git", "clean", "-fd", "tests"], cwd=worktree_dir)

            try:
                apply_code_edits(
                    worktree_dir,
                    [
                        CodeEditOp(
                            file_path=test_rel,
                            action="create",
                            content=result.parsed.test_code,
                        )
                    ],
                    allowed_prefixes=("tests/",),
                )
                compile_proc = run_hidden(
                    [str(python_exe), "-B", "-m", "py_compile", str(worktree_dir / test_rel)]
                )
                if compile_proc.returncode != 0:
                    detail = compile_proc.stderr or compile_proc.stdout
                    raise WorktreeOpError(f"py_compile failed on {test_rel}: {detail}")
                rc, collect_out = run_pytest_in_worktree(
                    worktree_dir=worktree_dir,
                    python_exe=python_exe,
                    targets=[test_rel],
                    collect_only=True,
                    timeout_sec=30.0,
                )
                if rc != 0:
                    raise WorktreeOpError(f"pytest collection failed ({rc}): {collect_out[-600:]}")
                collected = parse_collected_node_ids(collect_out)
                if not collected:
                    raise WorktreeOpError(f"No pytest test cases collected in {test_rel}")
                tautologies = tautological_assert_messages(result.parsed.test_code)
                if tautologies:
                    raise WorktreeOpError("Tautological assertions: " + "; ".join(tautologies))

                return TestWorkOutput(
                    test_file_path=test_rel,
                    test_code=result.parsed.test_code,
                    test_code_hash=sha256_text(result.parsed.test_code),
                    fail_to_pass_ids=collected,
                    pass_to_pass_targets=author_ctx.candidate_regression_files,
                    usage=total_usage,
                )
            except WorktreeOpError as exc:
                if attempt >= 2:
                    raise
                prompt = (
                    f"{base_prompt}\n\n"
                    f"Previous test file failed syntax or pytest collection: {exc}\n"
                    "Return valid pytest Python code."
                )

        raise WorktreeOpError("IndependentTestEngineer exhausted attempts.")
