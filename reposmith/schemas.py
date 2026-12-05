"""Typed data contracts, lifecycle states, and path-safety helpers."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class TaskLifecycleState(StrEnum):
    """Lifecycle states for a generated coding benchmark task."""

    DISCOVERED = "DISCOVERED"
    SPECIFIED = "SPECIFIED"
    ARTIFACTS_READY = "ARTIFACTS_READY"
    VALIDATING = "VALIDATING"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"


class RunStatus(StrEnum):
    """Execution status of a validation or generation run."""

    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"
    ERROR = "error"


class RepositorySnapshot(BaseModel):
    """Pinned pristine upstream repository metadata."""

    model_config = ConfigDict(frozen=True)

    upstream_url: str
    base_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    tree_hash: str
    license_name: str
    python_requires: str
    baseline_passed: bool
    baseline_summary: str


class Candidate(BaseModel):
    """Proposed new-feature task candidate before specification freeze."""

    candidate_id: str
    title: str
    feature_summary: str
    affected_symbols: list[str] = Field(default_factory=list)
    novelty_evidence: str = ""
    accepted: bool = False
    rejection_reason: str | None = None


class TaskSpec(BaseModel):
    """Frozen specification shared independently with solution and test authors."""

    model_config = ConfigDict(frozen=True)

    task_id: str
    version: int = Field(default=1, ge=1)
    title: str
    instruction_md: str
    acceptance_criteria: list[str]
    constraints: list[str] = Field(default_factory=list)
    frozen_hash: str


class ArtifactSet(BaseModel):
    """Cryptographic digest manifest for generated task artifacts."""

    model_config = ConfigDict(frozen=True)

    task_id: str
    spec_hash: str
    solution_patch_hash: str
    tests_hash: str
    package_hash: str


class RewardBreakdown(BaseModel):
    """Official Track 1 reward breakdown from Harbor verification."""

    fail_to_pass_passed: int = Field(ge=0)
    fail_to_pass_total: int = Field(ge=1)
    pass_to_pass_passed: int = Field(ge=0)
    pass_to_pass_total: int = Field(ge=0)
    reward: float | None = Field(default=None, ge=0.0, le=1.0)


class RunResult(BaseModel):
    """Recorded execution result from a pipeline or Harbor validation run."""

    run_id: str
    task_id: str
    stage: str
    status: RunStatus
    exit_code: int | None = None
    duration_sec: float = Field(ge=0.0)
    log_paths: list[str] = Field(default_factory=list)
    environment_digest: str | None = None
    reward_breakdown: RewardBreakdown | None = None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Evidence(BaseModel):
    """External provenance and verification evidence bundle for a task."""

    task_id: str
    snapshot: RepositorySnapshot
    artifacts: ArtifactSet
    runs: list[RunResult] = Field(default_factory=list)
    mutants_killed: int = Field(default=0, ge=0)
    mutants_total: int = Field(default=0, ge=0)
    model_usage: dict[str, object] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


def ensure_within_root(root: Path, candidate: Path) -> Path:
    """Resolve candidate path and reject traversal or symlinks escaping root."""
    resolved_root = root.resolve()
    resolved_candidate = (
        candidate.resolve()
        if candidate.is_absolute()
        else (resolved_root / candidate).resolve()
    )
    if not resolved_candidate.is_relative_to(resolved_root):
        raise ValueError(f"Path {candidate!s} escapes trusted root {resolved_root!s}")
    return resolved_candidate
