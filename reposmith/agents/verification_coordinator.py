"""VerificationCoordinator: deterministic differential evaluation & failure diagnosis."""

from __future__ import annotations

import shutil
from pathlib import Path
from uuid import uuid4

from reposmith.agents.contracts import (
    CodeEditOp,
    DiagnosticReport,
    FailureCategory,
    SolutionWorkOutput,
    TestWorkOutput,
)
from reposmith.agents.worktree_ops import (
    WorktreeOpError,
    apply_code_edits,
    apply_patch_in_worktree,
    parse_pytest_counts,
    resolve_click_test_python,
    run_pytest_in_worktree,
    validate_patch_applies,
)
from reposmith.sandbox.git_workspace import GitWorkspaceManager
from reposmith.validation.reward import compute_reward


class VerificationCoordinator:
    """Evaluates solution.patch and independent tests together in clean isolated worktrees."""

    def __init__(self, *, workspaces_root: Path, base_repo_dir: Path, base_commit: str) -> None:
        self.workspaces_root = workspaces_root.resolve()
        self.base_repo_dir = base_repo_dir
        self.base_commit = base_commit
        self.git_mgr = GitWorkspaceManager(self.workspaces_root)
        self.python_exe = resolve_click_test_python(self.workspaces_root)

    def _run_differential_pass(
        self,
        *,
        wt_rel: Path,
        test_output: TestWorkOutput,
        patch_text: str | None,
    ) -> tuple[int, int, int, int, str]:
        wt_path = self.git_mgr.create_isolated_worktree(
            base_repo_dir=self.base_repo_dir,
            worktree_dir=wt_rel,
            base_commit=self.base_commit,
        )
        try:
            if patch_text is not None:
                validate_patch_applies(wt_path, patch_text)
                apply_patch_in_worktree(wt_path, patch_text)

            apply_code_edits(
                wt_path,
                [
                    CodeEditOp(
                        file_path=test_output.test_file_path,
                        action="create",
                        content=test_output.test_code,
                    )
                ],
                allowed_prefixes=("tests/",),
            )

            _, feat_out = run_pytest_in_worktree(
                worktree_dir=wt_path,
                python_exe=self.python_exe,
                targets=test_output.fail_to_pass_ids,
                verbose=True,
                timeout_sec=90.0,
            )
            feat_counts = parse_pytest_counts(feat_out)
            feat_total = len(test_output.fail_to_pass_ids)
            feat_passed = feat_counts["passed"]

            # Fast fail before expensive 2,350-test regression suite when feature gate already fails
            if (patch_text is None and feat_passed > 0) or (
                patch_text is not None and feat_passed < feat_total
            ):
                return feat_passed, feat_total, 0, 0, f"=== FEATURE ===\n{feat_out}"

            reg_targets = test_output.pass_to_pass_targets or ["tests/test_basic.py"]
            reg_rc, reg_out = run_pytest_in_worktree(
                worktree_dir=wt_path,
                python_exe=self.python_exe,
                targets=reg_targets,
                timeout_sec=120.0,
            )
            reg_counts = parse_pytest_counts(reg_out)
            reg_passed = reg_counts["passed"]
            reg_failed = reg_counts["failed"] + reg_counts["error"]
            reg_total = reg_passed + reg_failed
            if reg_rc != 0 and reg_failed == 0:
                reg_total = max(1, reg_passed + 1)

            combined_log = f"=== FEATURE ===\n{feat_out}\n\n=== REGRESSION ===\n{reg_out}"
            return feat_passed, feat_total, reg_passed, reg_total, combined_log
        finally:
            try:
                self.git_mgr.remove_isolated_worktree(
                    base_repo_dir=self.base_repo_dir,
                    worktree_dir=wt_rel,
                )
            except Exception:
                shutil.rmtree(wt_path, ignore_errors=True)

    def verify_differential(
        self,
        *,
        run_id: str,
        solution: SolutionWorkOutput,
        tests: TestWorkOutput,
    ) -> DiagnosticReport:
        """Execute isolated NOP and Oracle differential pytest verification."""
        tag = uuid4().hex[:8]
        # 1. NOP pass (pristine base + new tests)
        try:
            (
                nop_f_pass,
                nop_f_tot,
                nop_r_pass,
                nop_r_tot,
                nop_log,
            ) = self._run_differential_pass(
                wt_rel=Path("_verify") / f"{run_id}-nop-{tag}",
                test_output=tests,
                patch_text=None,
            )
        except WorktreeOpError as exc:
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.HARNESS_ERROR,
                retry_target="tests",
                summary=f"NOP harness error: {exc}",
                details=str(exc),
            )

        nop_reward = compute_reward(
            fail_to_pass_passed=nop_f_pass,
            fail_to_pass_total=max(1, nop_f_tot),
            pass_to_pass_passed=nop_r_pass,
            pass_to_pass_total=nop_r_tot,
        )

        if nop_r_pass < nop_r_tot:
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.NOP_REGRESSION_FAIL,
                retry_target="tests",
                summary="Existing regression tests failed on pristine baseline.",
                details=nop_log[-1000:],
                nop_fail_to_pass_passed=nop_f_pass,
                nop_fail_to_pass_total=nop_f_tot,
                nop_pass_to_pass_passed=nop_r_pass,
                nop_pass_to_pass_total=nop_r_tot,
                nop_reward=nop_reward,
            )

        if nop_f_pass > 0:
            unexpected = [
                line.strip()
                for line in nop_log.splitlines()
                if " PASSED" in line and "::test_" in line
            ]
            unexpected_note = (
                f" Passing tests on baseline (MUST remove or make fail on baseline): {unexpected}"
                if unexpected
                else ""
            )
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.NOP_UNEXPECTED_PASS,
                retry_target="tests",
                summary=(
                    f"{nop_f_pass}/{nop_f_tot} new feature tests already passed on pristine "
                    f"baseline without solution.{unexpected_note}"
                ),
                details=nop_log[-1000:],
                nop_fail_to_pass_passed=nop_f_pass,
                nop_fail_to_pass_total=nop_f_tot,
                nop_pass_to_pass_passed=nop_r_pass,
                nop_pass_to_pass_total=nop_r_tot,
                nop_reward=nop_reward,
            )

        # 2. Oracle pass (pristine base + solution.patch + new tests)
        try:
            (
                ora_f_pass,
                ora_f_tot,
                ora_r_pass,
                ora_r_tot,
                ora_log,
            ) = self._run_differential_pass(
                wt_rel=Path("_verify") / f"{run_id}-oracle-{tag}",
                test_output=tests,
                patch_text=solution.patch_text,
            )
        except WorktreeOpError as exc:
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.PATCH_APPLY_ERROR,
                retry_target="solution",
                summary=f"Oracle patch application or execution failed: {exc}",
                details=str(exc),
                nop_fail_to_pass_passed=nop_f_pass,
                nop_fail_to_pass_total=nop_f_tot,
                nop_pass_to_pass_passed=nop_r_pass,
                nop_pass_to_pass_total=nop_r_tot,
                nop_reward=nop_reward,
            )

        ora_reward = compute_reward(
            fail_to_pass_passed=ora_f_pass,
            fail_to_pass_total=max(1, ora_f_tot),
            pass_to_pass_passed=ora_r_pass,
            pass_to_pass_total=ora_r_tot,
        )

        if ora_r_pass < ora_r_tot:
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.ORACLE_REGRESSION_FAIL,
                retry_target="solution",
                summary=(
                    f"Solution broke existing regression tests "
                    f"({ora_r_pass}/{ora_r_tot} passed)."
                ),
                details=ora_log[-1200:],
                nop_fail_to_pass_passed=nop_f_pass,
                nop_fail_to_pass_total=nop_f_tot,
                nop_pass_to_pass_passed=nop_r_pass,
                nop_pass_to_pass_total=nop_r_tot,
                oracle_fail_to_pass_passed=ora_f_pass,
                oracle_fail_to_pass_total=ora_f_tot,
                oracle_pass_to_pass_passed=ora_r_pass,
                oracle_pass_to_pass_total=ora_r_tot,
                nop_reward=nop_reward,
                oracle_reward=ora_reward,
            )

        if ora_f_pass < ora_f_tot:
            # Summarize failure without leaking hidden test code to solution author
            prefixes = ("FAILED", "E   ", "AssertionError", "TypeError", "AttributeError")
            summary_lines = [
                line
                for line in ora_log.splitlines()
                if line.startswith(prefixes)
            ]
            sanitized = "\n".join(summary_lines[:20]) or ora_log[-800:]
            lowered_err = sanitized.lower()
            is_test_sig_err = (
                "missing 1 required positional argument" in lowered_err
                or "positional arguments but" in lowered_err
            )
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.ORACLE_FEATURE_FAIL,
                retry_target="tests" if is_test_sig_err else "solution",
                summary=(
                    f"Oracle passed {ora_f_pass}/{ora_f_tot} feature tests "
                    f"(reward={ora_reward:.2f})."
                ),
                details=sanitized,
                nop_fail_to_pass_passed=nop_f_pass,
                nop_fail_to_pass_total=nop_f_tot,
                nop_pass_to_pass_passed=nop_r_pass,
                nop_pass_to_pass_total=nop_r_tot,
                oracle_fail_to_pass_passed=ora_f_pass,
                oracle_fail_to_pass_total=ora_f_tot,
                oracle_pass_to_pass_passed=ora_r_pass,
                oracle_pass_to_pass_total=ora_r_tot,
                nop_reward=nop_reward,
                oracle_reward=ora_reward,
            )

        return DiagnosticReport(
            passed=True,
            failure_category=FailureCategory.NONE,
            retry_target="none",
            summary=(
                f"Local differential check passed: NOP reward={nop_reward:.2f} "
                f"({nop_f_pass}/{nop_f_tot} feature, {nop_r_pass}/{nop_r_tot} regression); "
                f"Oracle reward={ora_reward:.2f} "
                f"({ora_f_pass}/{ora_f_tot} feature, {ora_r_pass}/{ora_r_tot} regression)."
            ),
            nop_fail_to_pass_passed=nop_f_pass,
            nop_fail_to_pass_total=nop_f_tot,
            nop_pass_to_pass_passed=nop_r_pass,
            nop_pass_to_pass_total=nop_r_tot,
            oracle_fail_to_pass_passed=ora_f_pass,
            oracle_fail_to_pass_total=ora_f_tot,
            oracle_pass_to_pass_passed=ora_r_pass,
            oracle_pass_to_pass_total=ora_r_tot,
            nop_reward=nop_reward,
            oracle_reward=ora_reward,
        )
