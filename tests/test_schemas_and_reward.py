"""Tests for schemas, path safety, and official Track 1 reward calculations."""

from __future__ import annotations

from pathlib import Path

import pytest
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
