"""Typed state machine, checkpoint, and run-manifest models for the task factory."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from reposmith.agents.contracts import (
    ArchitectProposal,
    CriticDecision,
    DiagnosticReport,
    SolutionWorkOutput,
    TestWorkOutput,
)
from reposmith.providers.models import TokenBudget
from reposmith.schemas import (
    ArtifactSet,
    Candidate,
    RepositorySnapshot,
    TaskLifecycleState,
    TaskSpec,
)


class StageRecord(BaseModel):
    """Execution and provenance telemetry for one pipeline stage."""

    stage: TaskLifecycleState
    agent_role: str
    attempt: int = Field(ge=1)
    status: str
    started_at: datetime
    finished_at: datetime
    duration_sec: float = Field(ge=0.0)
    tokens_used: int = Field(default=0, ge=0)
    cache_hits: int = Field(default=0, ge=0)
    model_used: str = ""
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    details: str = ""


class TaskRunCheckpoint(BaseModel):
    """Resumable per-task state persisted atomically across stage transitions."""

    run_id: str
    task_id: str
    slug: str | None = None
    stage: TaskLifecycleState = TaskLifecycleState.DISCOVERED
    attempt: int = Field(default=1, ge=1)
    max_retries: int = Field(default=3, ge=1)
    cancel_requested: bool = False

    candidate: Candidate | None = None
    proposal: ArchitectProposal | None = None
    spec: TaskSpec | None = None
    solution: SolutionWorkOutput | None = None
    tests: TestWorkOutput | None = None
    diagnostic: DiagnosticReport | None = None
    packaged_task_dir: str | None = None
    artifacts: ArtifactSet | None = None
    lint_findings: list[str] = Field(default_factory=list)
    harbor_docker_verified: bool = False

    stage_records: list[StageRecord] = Field(default_factory=list)
    models_used: list[str] = Field(default_factory=list)
    error_history: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def invalidate_from_spec(self) -> None:
        """Clear dependent solution, test, verification, and package artifacts."""
        self.solution = None
        self.tests = None
        self.diagnostic = None
        self.packaged_task_dir = None
        self.artifacts = None
        self.lint_findings = []
        self.harbor_docker_verified = False


class FactoryRunManifest(BaseModel):
    """Top-level persisted manifest for a factory generation run."""

    run_id: str
    snapshot: RepositorySnapshot
    status: str = "running"
    cancel_requested: bool = False
    max_tasks: int = Field(default=1, ge=1)
    pool_size: int = Field(default=5, ge=1)
    candidate_pool: list[ArchitectProposal] = Field(default_factory=list)
    critic_decisions: list[CriticDecision] = Field(default_factory=list)
    task_ids: list[str] = Field(default_factory=list)
    accepted_task_ids: list[str] = Field(default_factory=list)
    rejected_task_ids: list[str] = Field(default_factory=list)
    llm_model: str = ""
    models_used: list[str] = Field(default_factory=list)
    budget: TokenBudget = Field(default_factory=TokenBudget)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
