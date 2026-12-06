"""VerificationCoordinator: deterministic differential evaluation & failure diagnosis."""

from __future__ import annotations

import ast
import re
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
    resolve_repo_test_python,
    run_pytest_in_worktree,
    validate_patch_applies,
)
from reposmith.sandbox.git_workspace import GitWorkspaceManager
from reposmith.validation.reward import compute_reward


def feature_gate_counts(*, passed: int, failed: int, collected: int) -> tuple[int, int]:
    """Return ``(passed, total)`` for a feature suite, ignoring skips.

    A skipped parametrization is not a failed test. A suite that only skips
    still fails the gate, because it produced no evidence.
    """
    executed = passed + failed
    if executed == 0:
        return 0, collected
    return passed, executed


def passed_node_ids(log: str) -> list[str]:
    """Return pytest node ids that the log marks as PASSED."""
    found: list[str] = []
    for line in log.splitlines():
        if " PASSED" not in line or "::test_" not in line:
            continue
        token = line.strip().split()[0].replace("\\", "/")
        if "::test_" in token:
            found.append(token)
    return found


def drop_test_functions(source: str, drop_names: set[str]) -> str:
    """Remove top-level test functions whose names are in ``drop_names``."""
    tree = ast.parse(source)
    tree.body = [
        node
        for node in tree.body
        if not (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name in drop_names
        )
    ]
    ast.fix_missing_locations(tree)
    return ast.unparse(tree) + "\n"


def oracle_feature_retry_target(error_text: str) -> str:
    """Choose who should repair an oracle feature failure.

    Constructor misuse and abstract-class instantiation are test-author mistakes.
    The solution cannot make an existing abstract base instantiable, and it should
    not grow constructor parameters the specification did not add.
    """
    lowered = error_text.lower()
    test_authored = (
        "missing 1 required positional argument" in lowered
        or "positional arguments but" in lowered
        or "can't instantiate abstract class" in lowered
        or "cannot instantiate abstract class" in lowered
        or (
            "__init__()" in lowered
            and "unexpected keyword argument" in lowered
        )
        or "deprecationwarning" in lowered
        or "is deprecated and will be removed" in lowered
    )
    return "tests" if test_authored else "solution"


class VerificationCoordinator:
    """Evaluates solution.patch and independent tests together in clean isolated worktrees."""

    def __init__(self, *, workspaces_root: Path, base_repo_dir: Path, base_commit: str) -> None:
        self.workspaces_root = workspaces_root.resolve()
        self.base_repo_dir = base_repo_dir
        self.base_commit = base_commit
        self.git_mgr = GitWorkspaceManager(self.workspaces_root)
        repo_name = Path(base_repo_dir).name
        self.python_exe = resolve_repo_test_python(self.workspaces_root, Path(repo_name))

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
            feat_passed, feat_total = feature_gate_counts(
                passed=feat_counts["passed"],
                failed=feat_counts["failed"] + feat_counts["error"],
                collected=len(test_output.fail_to_pass_ids),
            )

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
        if not tests.fail_to_pass_ids:
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.HARNESS_ERROR,
                retry_target="tests",
                summary=(
                    "Feature suite is empty. A task cannot be accepted without at least one "
                    "fail-to-pass test."
                ),
            )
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
            fail_to_pass_passed=min(nop_f_pass, nop_f_tot),
            fail_to_pass_total=nop_f_tot,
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
            passed_ids = passed_node_ids(nop_log)
            kept = [
                node_id
                for node_id in tests.fail_to_pass_ids
                if node_id.replace("\\", "/") not in set(passed_ids)
            ]
            if kept and len(kept) < len(tests.fail_to_pass_ids):
                drop_names = {
                    node_id.rsplit("::", 1)[-1].split("[", 1)[0] for node_id in passed_ids
                }
                trimmed_code = drop_test_functions(tests.test_code, drop_names)
                trimmed = tests.model_copy(
                    update={
                        "test_code": trimmed_code,
                        "fail_to_pass_ids": kept,
                    }
                )
                report = self.verify_differential(
                    run_id=run_id,
                    solution=solution,
                    tests=trimmed,
                )
                if report.revised_test_code is None:
                    report = report.model_copy(
                        update={
                            "revised_test_code": trimmed_code,
                            "revised_fail_to_pass_ids": kept,
                        }
                    )
                return report
            unexpected = passed_ids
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
            fail_to_pass_passed=min(ora_f_pass, ora_f_tot),
            fail_to_pass_total=ora_f_tot,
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
            # Keep exception lines and frames inside the patched sources.
            # Do not include hidden test source from the traceback.
            patched_paths = [
                path.replace("\\", "/")
                for path in re.findall(r"^diff --git a/(.+?) b/", solution.patch_text, re.M)
            ]
            prefixes = ("FAILED", "E   ", "AssertionError", "TypeError", "AttributeError")
            summary_lines = [
                line
                for line in ora_log.splitlines()
                if line.startswith(prefixes)
                or any(path in line.replace("\\", "/") for path in patched_paths)
            ]
            sanitized = "\n".join(summary_lines[:24]) or ora_log[-800:]
            return DiagnosticReport(
                passed=False,
                failure_category=FailureCategory.ORACLE_FEATURE_FAIL,
                retry_target=oracle_feature_retry_target(sanitized),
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
