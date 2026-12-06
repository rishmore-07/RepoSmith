# Orchestration & State Machine

`TaskFactoryPipeline` in [`reposmith/pipeline/orchestrator.py`](../../reposmith/pipeline/orchestrator.py) drives every candidate task through an explicit `TaskLifecycleState` state machine backed by atomic JSON checkpoints under `outputs/runs/<run_id>/`.

![End-to-End Task Generation Flow](../assets/diagrams/task-generation-flow.svg)

## Typed Lifecycle States

Defined in [`reposmith/schemas.py`](../../reposmith/schemas.py#L12-L20):

```mermaid
stateDiagram-v2
    [*] --> DISCOVERED: "Analyst & Architect + Critic approval"
    DISCOVERED --> SPECIFIED: "Frozen TaskSpec hash persisted"
    SPECIFIED --> ARTIFACTS_READY: "Solution edits & feature tests generated"
    ARTIFACTS_READY --> ARTIFACTS_READY: "Bounded retry on compile/anchor error"
    ARTIFACTS_READY --> VALIDATING: "Differential lint & Docker guard passed"
    VALIDATING --> SPECIFIED: "Oracle or NOP failure triggers invalidation"
    VALIDATING --> ACCEPTED: "NOP=0.0, Oracle=1.0, Mutation >= target, Harbor pass"
    DISCOVERED --> REJECTED: "Critic veto or novelty collision"
    ARTIFACTS_READY --> REJECTED: "Retries exhausted or budget exceeded"
    VALIDATING --> REJECTED: "Max retries exhausted or mutation below gate"
```

## Multi-Agent Separation of Duties

![Multi-Agent Boundaries](../assets/diagrams/multi-agent-boundaries.svg)

RepoSmith prevents test gaming and spec-leakage by enforcing strict Pydantic input/output boundaries ([`reposmith/agents/contracts.py`](../../reposmith/agents/contracts.py)):

1. **Analyst (`analyst.py`)**: Summarizes repository health, test patterns, and module architecture from the deterministic `RepoKnowledgeGraph`.
2. **TaskArchitect (`architect.py`)**: Proposes candidate feature extensions (`ArchitectProposal`) anchored to existing symbols and public APIs (`pool_size` candidates per wave).
3. **Critic (`critic.py`)**: Filters candidates for scope creep, triviality, testability, novelty collision (`CriticDecision`), and existing-task overlap (`--avoid-existing`).
4. **Specification Agent (`specification.py`)**: Freezes an immutable `TaskSpec` (`frozen_hash`) with explicit `instruction_md`, `acceptance_criteria`, and `constraints`. **The specification never embeds test assertions or solution patch internals.**
5. **Solution Engineer (`solution_engineer.py`)**: Receives **only** the frozen spec and bounded target source slices; outputs atomic `CodeEditOp` replacements validated against unique AST/string anchors and `py_compile`.
6. **Test Engineer (`test_engineer.py`)**: Receives **only** the frozen spec (`TestAuthorContext` without seeing `solution.patch`) plus repository pytest conventions, preventing implementation-coupled tautological assertions.
7. **Verification Coordinator (`verification_coordinator.py`)**: Runs local differential checks (NOP fails, Oracle passes feature + full regression suite), static/Docker guards, and hands off accepted candidates to `TestImprovementPipeline` and `HarborRunner`.

## Resumability, Waves, and Budgets

- **Wave Loop**: `generate` runs up to `--max-waves` (`1–4`, default `2`), expanding the proposal pool while steering away from already accepted slugs (`--avoid-existing`).
- **Checkpoint Invalidation**: When a candidate fails downstream validation and retries, `TaskRunCheckpoint.invalidate_from_spec()` clears dependent `solution`, `tests`, `diagnostic`, `packaged_task_dir`, and `harbor_docker_verified` state cleanly so retries never reuse stale patches.
- **Hard Resource Ceilings**: Every run tracks `TokenBudget` (`--budget-tokens`, `--max-calls`) and `cancel_requested` flags checked between stages, enabling interruption and resumption via `--resume <run_id>` or `/api/runs/{run_id}/resume`.
