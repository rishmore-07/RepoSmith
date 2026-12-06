# Architecture Overview

RepoSmith is structured as a deterministic, proof-carrying software pipeline rather than a single monolithic prompt wrapper. Each concern—static repository analysis, bounded LLM synthesis, AST adversarial mutation testing, autonomous test repair, isolated Harbor Docker verification, and FastAPI/React observability—is isolated into typed modules with persisted artifacts.

![High-Level Architecture](../assets/diagrams/architecture-high-level.svg)

## Subsystems & Module Inventory

| Layer | Package / Path | Responsibility | Key Entrypoints / Models |
|---|---|---|---|
| **Repository Intelligence** | [`reposmith/intelligence/`](../../reposmith/intelligence/analyzer.py) | Deterministic AST indexing, import dependency graph, doc inventory, test mapping, novelty scoring, and bounded snippet retrieval cached by `(upstream_url, commit_sha)`. | `analyze_repository()`, `retrieve_context()`, `check_feature_novelty()` |
| **Multi-Agent Synthesis** | [`reposmith/agents/`](../../reposmith/agents/contracts.py) | Role-separated Pydantic agents for repository diagnosis, proposal generation, novelty vetting, frozen specification authoring, exact patch editing, test authoring, and mutation repair. | `ArchitectPoolOutput`, `SpecAuthorOutput`, `SolutionWorkOutput`, `TestWorkOutput`, `TestRepairDraft` |
| **Pipeline State Machine** | [`reposmith/pipeline/`](../../reposmith/pipeline/orchestrator.py) | Checkpointed `TaskLifecycleState` execution (`DISCOVERED -> SPECIFIED -> ARTIFACTS_READY -> VALIDATING -> ACCEPTED/REJECTED`), bounded retries, waves, and token budgets. | `TaskFactoryPipeline`, `TestImprovementPipeline`, `replay_benchmark()`, `export_benchmark()` |
| **Adversarial Validation** | [`reposmith/validation/`](../../reposmith/validation/mutation.py) | Scoped AST mutant synthesis (5 mutation categories) + parallel isolated pytest execution + Harbor `0.25.x` NOP (`0.0`) / Oracle (`1.0`) container trials. | `HarborRunner`, `MutationReport`, `HarborValidationReport` |
| **Security & Sandboxing** | [`reposmith/sandbox/`](../../reposmith/sandbox/docker_guard.py) | Path confinement, git clean-room worktrees, environment sanitization, secret redaction, static package linting, and Dockerfile/test-script containment checks. | `ensure_within_root()`, `docker_guard`, `git_workspace` |
| **Packaging & CLI** | [`reposmith/cli.py`](../../reposmith/cli.py) | Typer + Rich CLI exposing 10 deterministic commands (`version`, `check-env`, `inspect`, `generate`, `validate`, `mutate`, `improve`, `replay`, `report`, `export`). | `reposmith` console entrypoint |
| **Web Control Plane** | [`backend/`](../../backend/app.py) & [`frontend/`](../../frontend/src/App.tsx) | FastAPI server with SSE live run streaming and built React 18 / TypeScript UI across 10 workspace views (served together on port `8050` in Docker). | `/api/health`, `/api/overview`, `/api/runs/*`, `/api/tasks/*`, `/api/export/*` |

## Complete System Topology

![Detailed System Architecture](../assets/diagrams/system-architecture-detailed.svg)

## Technology Stack

- **Core Runtime**: Python `3.13` (`requires-python >= 3.11`), Typer `>= 0.15`, Rich `>= 14.0`, Pydantic `>= 2.10`.
- **LLM Integration**: Multi-provider client ([`reposmith/providers/`](../../reposmith/providers/base.py)) supporting Gemini (`gemini/gemini-2.5-flash`, `gemini/gemini-3.1-flash-lite`) and OpenAI-compatible endpoints, fronted by disk response caching and hard `TokenBudget` accounting.
- **Validation Harness**: Official `harbor==0.25.*` CLI (`0.25.0` verified) orchestrating isolated Docker trials (`nop` and `oracle` agents) plus CTRF XML/JSON parsing.
- **Web Interface**: FastAPI (`>= 0.115`) + Uvicorn + Server-Sent Events (SSE) serving a Vite + TypeScript + React UI without external CSS framework bloat.

## Further Reading

- [Orchestration & State Machine](./orchestration.md)
- [Repository Intelligence](./repository-intelligence.md)
- [AST Mutation Engine](./mutation-engine.md)
- [Autonomous Test Repair Loop](./test-repair.md)
- [Harbor Validation & Replay](./harbor-validation.md)
- [Security & Sandboxing](./security.md)
- [Docker Deployment](./deployment.md)
