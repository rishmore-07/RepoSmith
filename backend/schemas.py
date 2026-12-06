"""Typed request and response contracts for the RepoSmith web API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class DockerStatusInfo(BaseModel):
    connected: bool
    info: str
    harbor_version: str = "0.25.0"
    isolated_sandbox_policy: str = (
        "Harbor evaluation sandboxes run in separate --network=none Linux containers "
        "with zero API keys, zero host Docker socket, and no privileged mode."
    )


class ProviderCapabilityInfo(BaseModel):
    active_provider: str
    active_model: str
    fallback_model: str | None = None
    available_providers: list[str]
    model_presets: dict[str, list[str]]
    configured_keys: dict[str, bool]
    approved_repositories: list[str]
    pinned_base_commit: str


class MutantSummaryView(BaseModel):
    mutant_id: str
    file_path: str
    symbol_name: str
    line_number: int
    category: str
    description: str
    status: str
    duration_sec: float = 0.0
    reason: str = ""
    patch_preview: str = ""


class RepairIterationView(BaseModel):
    iteration: int
    before_score_strict: float
    after_score_strict: float
    killed_before: int
    killed_after: int
    survived_before: int
    survived_after: int
    accepted: bool
    oracle_passed: bool
    baseline_failed_all: bool
    test_node_count: int
    duration_sec: float
    tokens_used: int = 0
    reasoning_summary: str = ""
    gaps_targeted: list[str] = Field(default_factory=list)
    diagnostic_note: str = ""


class MutationShowcasePayload(BaseModel):
    task_slug: str
    run_id: str
    is_historical: bool = True
    initial_mutation_score: float
    final_mutation_score: float
    score_delta: float
    initial_killed: int
    final_killed: int
    initial_survived: int
    final_survived: int
    total_mutants: int
    duration_sec: float
    total_tokens: int
    harbor_nop_rewards: list[float] = Field(default_factory=list)
    harbor_oracle_rewards: list[float] = Field(default_factory=list)
    test_improvement_patch: str = ""
    iterations: list[RepairIterationView] = Field(default_factory=list)
    before_mutants: list[MutantSummaryView] = Field(default_factory=list)
    after_mutants: list[MutantSummaryView] = Field(default_factory=list)


class TaskSummaryView(BaseModel):
    slug: str
    title: str
    component: str
    difficulty: str
    base_commit: str
    patch_added: int
    patch_removed: int
    harbor_nop_rewards: list[float] = Field(default_factory=list)
    harbor_oracle_rewards: list[float] = Field(default_factory=list)
    feature_passed: int = 0
    feature_total: int = 0
    regression_passed: int = 0
    regression_failed: int = 0
    mutation_before: float | None = None
    mutation_after: float | None = None
    mutants_killed: int = 0
    mutants_survived: int = 0
    models_used: list[str] = Field(default_factory=list)
    is_historical: bool = False
    accepted: bool = False


class TaskDetailView(TaskSummaryView):
    instruction_md: str
    task_toml: str
    dockerfile: str
    solution_patch: str
    test_file_name: str
    test_code: str
    fail_to_pass: list[str] = Field(default_factory=list)
    pass_to_pass_count: int = 0
    harbor_nop_log: str = ""
    harbor_oracle_log: str = ""
    harbor_manifest_id: str = ""
    test_improvement_patch: str = ""
    improvement_iterations: list[RepairIterationView] = Field(default_factory=list)
    mutants: list[MutantSummaryView] = Field(default_factory=list)
    artifact_hashes: dict[str, str] = Field(default_factory=dict)


class RunLogEntry(BaseModel):
    seq: int
    timestamp: datetime
    message: str


class RunStatusView(BaseModel):
    run_id: str
    mode: Literal["live", "demo"] = "live"
    is_historical: bool = False
    status: str
    cancel_requested: bool = False
    is_active: bool = False
    llm_model: str = ""
    models_used: list[str] = Field(default_factory=list)
    upstream_url: str = ""
    base_commit: str = ""
    max_tasks: int = 1
    pool_size: int = 3
    budget: dict[str, Any] = Field(default_factory=dict)
    accepted_task_ids: list[str] = Field(default_factory=list)
    rejected_task_ids: list[str] = Field(default_factory=list)
    critic_decisions: list[dict[str, Any]] = Field(default_factory=list)
    tasks: list[dict[str, Any]] = Field(default_factory=list)
    logs: list[RunLogEntry] = Field(default_factory=list)
    last_heartbeat: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    error_message: str | None = None
    resumable: bool = False


class GenerateRunRequest(BaseModel):
    upstream_url: str = "https://github.com/pallets/click"
    base_commit: str = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
    llm_provider: Literal["gemini", "openai"] = "gemini"
    llm_model: str = "gemini/gemini-3.5-flash-lite"
    llm_fallback_model: str | None = "gemini/gemini-3.1-flash-lite"
    max_tasks: int = Field(default=1, ge=1, le=5)
    pool_size: int = Field(default=3, ge=1, le=12)
    max_waves: int = Field(default=2, ge=1, le=4)
    max_retries: int = Field(default=2, ge=1, le=5)
    budget_tokens: int = Field(default=120_000, ge=5_000, le=2_000_000)
    max_calls: int = Field(default=45, ge=5, le=500)
    improve_tests: bool = True
    target_score: float = Field(default=0.90, ge=0.5, le=1.0)
    run_harbor: bool = False
    harbor_repeats: int = Field(default=1, ge=1, le=5)
    workers: int = Field(default=4, ge=1, le=8)
    avoid_existing: bool = True


class ResumeRunRequest(BaseModel):
    llm_provider: Literal["gemini", "openai"] | None = None
    llm_model: str | None = None
    llm_fallback_model: str | None = None
    budget_tokens: int = Field(default=200_000, ge=5_000, le=2_000_000)
    max_calls: int = Field(default=60, ge=5, le=500)
    improve_tests: bool = True
    target_score: float = Field(default=0.90, ge=0.5, le=1.0)
    run_harbor: bool = False
    harbor_repeats: int = Field(default=1, ge=1, le=5)
    workers: int = Field(default=4, ge=1, le=8)


class InspectRepoRequest(BaseModel):
    upstream_url: str = "https://github.com/pallets/click"
    base_commit: str = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
    use_cache: bool = True
    max_opportunities: int = Field(default=12, ge=1, le=30)


class OverviewResponse(BaseModel):
    app_version: str = "0.1.0"
    docker: DockerStatusInfo
    provider_info: ProviderCapabilityInfo
    benchmark_summary: dict[str, Any] = Field(default_factory=dict)
    export_verification: dict[str, Any] = Field(default_factory=dict)
    mutation_showcase: MutationShowcasePayload | None = None
    tasks: list[TaskSummaryView] = Field(default_factory=list)
    recent_runs: list[RunStatusView] = Field(default_factory=list)

