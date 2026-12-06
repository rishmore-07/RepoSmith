"""Tests for schemas, path safety, and official Track 1 reward calculations."""

from __future__ import annotations

from pathlib import Path

import pytest
from reposmith.agents.solution_engineer import assert_patch_preserves_existing_code
from reposmith.agents.worktree_ops import WorktreeOpError
from reposmith.schemas import (
    RepositorySnapshot,
    TaskLifecycleState,
    ensure_within_root,
)
from reposmith.validation.reward import compute_reward, parse_reward_text


def test_reward_all_pass_returns_one() -> None:
    assert (
        compute_reward(
            fail_to_pass_passed=4,
            fail_to_pass_total=4,
            pass_to_pass_passed=100,
            pass_to_pass_total=100,
        )
        == 1.0
    )


def test_reward_partial_feature_pass_returns_fraction() -> None:
    assert compute_reward(
        fail_to_pass_passed=3,
        fail_to_pass_total=4,
        pass_to_pass_passed=50,
        pass_to_pass_total=50,
    ) == pytest.approx(0.75)


def test_reward_any_regression_failure_forces_zero() -> None:
    assert (
        compute_reward(
            fail_to_pass_passed=4,
            fail_to_pass_total=4,
            pass_to_pass_passed=99,
            pass_to_pass_total=100,
        )
        == 0.0
    )


def test_reward_nop_baseline_is_zero() -> None:
    assert (
        compute_reward(
            fail_to_pass_passed=0,
            fail_to_pass_total=5,
            pass_to_pass_passed=2350,
            pass_to_pass_total=2350,
        )
        == 0.0
    )


def test_parse_reward_text_edge_cases() -> None:
    assert parse_reward_text("1\n") == 1.0
    assert parse_reward_text("0.5") == 0.5
    assert parse_reward_text("") is None
    assert parse_reward_text("nan") is None
    assert parse_reward_text("1.5") is None
    assert parse_reward_text("abc") is None


def test_ensure_within_root_rejects_traversal(tmp_path: Path) -> None:
    inside = ensure_within_root(tmp_path, Path("sub/file.txt"))
    assert inside == (tmp_path / "sub/file.txt").resolve()

    with pytest.raises(ValueError):
        ensure_within_root(tmp_path, Path("../escape.txt"))


def test_repository_snapshot_and_lifecycle_enum() -> None:
    snap = RepositorySnapshot(
        upstream_url="https://github.com/pallets/click",
        base_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
        tree_hash="deadbeef",
        license_name="BSD-3-Clause",
        python_requires=">=3.11",
        baseline_passed=True,
        baseline_summary="2350 passed",
    )
    assert snap.baseline_passed is True
    assert TaskLifecycleState.ACCEPTED.value == "ACCEPTED"


def test_skipped_feature_tests_are_not_counted_as_failures() -> None:
    from reposmith.agents.verification_coordinator import feature_gate_counts

    assert feature_gate_counts(passed=3, failed=0, collected=6) == (3, 3)
    assert feature_gate_counts(passed=0, failed=0, collected=6) == (0, 6)
    assert feature_gate_counts(passed=1, failed=2, collected=6) == (1, 3)


def test_oracle_feature_failures_caused_by_the_test_route_to_tests() -> None:
    from reposmith.agents.verification_coordinator import oracle_feature_retry_target

    abstract = (
        "E       TypeError: Can't instantiate abstract class Parameter without "
        "an implementation for abstract methods '_parse_decls', 'add_to_parser'"
    )
    constructor = (
        "E       TypeError: UsageError.__init__() got an unexpected keyword argument 'exit_code'"
    )
    solution_bug = "E       TypeError: echo() got multiple values for argument 'nl'"
    deprecated = (
        "E       assert not DeprecationWarning(\"'get_text_stream' is deprecated and "
        "will be removed in Click 9.0.\")"
    )
    assert oracle_feature_retry_target(abstract) == "tests"
    assert oracle_feature_retry_target(constructor) == "tests"
    assert oracle_feature_retry_target(deprecated) == "tests"
    assert oracle_feature_retry_target(solution_bug) == "solution"


def test_baseline_passing_tests_can_be_identified_and_removed() -> None:
    from reposmith.agents.verification_coordinator import drop_test_functions, passed_node_ids

    log = (
        "tests/test_feature_demo.py::test_keep FAILED\n"
        "tests/test_feature_demo.py::test_drop PASSED [ 50%]\n"
    )
    assert passed_node_ids(log) == ["tests/test_feature_demo.py::test_drop"]
    source = "def test_keep():\n    assert False\n\ndef test_drop():\n    assert True\n"
    trimmed = drop_test_functions(source, {"test_drop"})
    assert "def test_keep" in trimmed
    assert "def test_drop" not in trimmed


def test_unicode_or_assertions_are_rejected_as_tautologies() -> None:
    from reposmith.validation.test_quality import tautological_assert_messages

    weak = 'def test_xss():\n    res = "<"\n    assert "<" not in res or "\\u003c" in res\n'
    strict = 'def test_xss():\n    res = "\\\\u003c"\n    assert res == "\\\\u003c"\n'
    assert tautological_assert_messages(weak)
    assert tautological_assert_messages(strict) == []


def test_static_no_network_fallback_is_only_for_fully_closed_policies() -> None:
    from reposmith.validation.harbor_static_isolation import policies_use_only_no_network

    assert policies_use_only_no_network(["no-network", "no-network"])
    assert not policies_use_only_no_network(["no-network", "public"])
    assert not policies_use_only_no_network([])


def test_destructive_solution_patches_are_rejected() -> None:
    rewrite = "--- a/src/pkg.py\n+++ b/src/pkg.py\n" + ("-old\n" * 50) + ("+new\n" * 10)
    additive = "--- a/src/pkg.py\n+++ b/src/pkg.py\n" + ("-old\n" * 4) + ("+new\n" * 12)
    with pytest.raises(WorktreeOpError):
        assert_patch_preserves_existing_code(rewrite)
    assert_patch_preserves_existing_code(additive)
