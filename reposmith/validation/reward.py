"""Official Track 1 reward computation and Harbor reward file parsing."""

from __future__ import annotations

import math


def compute_reward(
    *,
    fail_to_pass_passed: int,
    fail_to_pass_total: int,
    pass_to_pass_passed: int,
    pass_to_pass_total: int,
) -> float:
    """Compute official Track 1 Harbor reward (technical-report.pdf p.3).

    Rules:
    - If any regression test (`pass_to_pass`) fails, reward is 0.0.
    - If all feature tests (`fail_to_pass`) pass (and no regression fails), reward is 1.0.
    - Otherwise, reward is the fractional share of passing feature tests.
    """
    if fail_to_pass_total <= 0:
        raise ValueError("fail_to_pass_total must be >= 1")
    if not (0 <= fail_to_pass_passed <= fail_to_pass_total):
        raise ValueError("fail_to_pass_passed must be between 0 and fail_to_pass_total")
    if pass_to_pass_total < 0 or not (0 <= pass_to_pass_passed <= pass_to_pass_total):
        raise ValueError("pass_to_pass_passed must be between 0 and pass_to_pass_total")

    if pass_to_pass_passed < pass_to_pass_total:
        return 0.0
    if fail_to_pass_passed == fail_to_pass_total:
        return 1.0
    return fail_to_pass_passed / fail_to_pass_total


def parse_reward_text(raw: str) -> float | None:
    """Parse `/logs/verifier/reward.txt` content; return None on empty/invalid/non-finite."""
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        value = float(stripped)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0.0 or value > 1.0:
        return None
    return value
