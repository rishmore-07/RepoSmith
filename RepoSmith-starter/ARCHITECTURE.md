# Architecture

## Scope
Python-first local factory, proposed Click source, configurable Gemini or other permitted provider. Python state machine, Pydantic schemas, Git, AST, pytest, Docker and Harbor. Optional FastAPI + SQLite + React/TypeScript dashboard after core acceptance. No unnecessary distributed services.

```mermaid
flowchart TD
 A[Repository Intelligence] --> B[Feature Generation]
 B --> C[Isolated Solution & Test Generation]
 C --> D[Harbor Docker Validation: NOP = 0 · Oracle = 1]
 D --> E[Adversarial AST Mutation Engine]
 E --> F{Mutation score >= target?}
 F -->|No: bounded <=3 repair iterations| G[AI Test Repair Agent]
 G --> D
 F -->|Yes| H[Quality-Gated Task Export & Evidence]
 H --> I[Five-task diversity gate and replay]
```

## Modules
`reposmith/intelligence`: AST symbol map, tests, dependencies, relevant context retrieval, existing feature search.
`reposmith/providers`: configurable model API, structured outputs, timeout, usage reporting, cache keyed by inputs/model/schema.
`reposmith/pipeline`: stage orchestration, cancellation, checkpoints, bounded retries, immutable run IDs, bounded adversarial test improvement loop (`TestImprovementPipeline`), cross-task diversity/patch-disjointness (`diversity.py`), and benchmark replay/reporting/export (`benchmark.py`).
`reposmith/agents`: analyst, architect, critic, specification, solution (AST symbol-span editing with `replace_symbol`/`insert_method`/`insert_after_symbol`/`append_module` and atomic rollback), independent test author, verification coordinator (fast feature-first differential evaluation), packaging agent, and `AdversarialTestRepairAgent`. These are logical roles, not claims of independent models.
`reposmith/sandbox`: safe workspace management, Docker security guard, Windows-safe hidden process runner (`CREATE_NO_WINDOW`).
`reposmith/validation`: Harbor 0.25.x runner (`nop` / `oracle`), reward parser, deterministic AST `MutationRunner`, leakage, diversity, and provenance.
`reposmith/packaging`: exact official schema, LF-normalized package assembly, deterministic archive, external evidence.
`backend/`, `frontend/`: FastAPI control-plane API (`backend/app.py`, `service.py`, `schemas.py`) with real-time SSE streaming, cancellation/resume, offline guided Demo Mode highlighting the 69.57% → 100.00% AST mutation self-repair USP, React/TypeScript dashboard (`frontend/`), and multi-stage non-root Docker Compose deployment (`Dockerfile`, `docker-compose.yml`, optional opt-in `docker-compose.harbor.yml`).

## Data contracts
- RepositorySnapshot: upstream URL, commit SHA, tree hash, dependency lock, baseline result.
- Candidate: ID, feature proposal, affected symbols, novelty evidence, rejection reason.
- TaskSpec: version, user-facing instruction, behavioral acceptance criteria, constraints, frozen hash.
- ArtifactSet: task ID, spec hash, solution patch hash, hidden test hash, package hash.
- RunResult: run ID, task ID, stage, status, exit code, duration, log paths, environment digest, actual test/reward outputs.
- Evidence: references to runs, hashes, mutation classifications (`killed`/`survived`/`invalid`/`timed_out`/`suspected_equivalent`), test improvement diffs, model usage, limitations; not a cryptographic proof of semantic correctness.

## Lifecycle
DISCOVERED → SPECIFIED → ARTIFACTS_READY → VALIDATING → MUTATION_AUDIT → IMPROVED / ACCEPTED / REJECTED. Interrupted stages are resumable. Retry only failed stages with bounded budget and new artifact versions. Any changed spec, test or solution invalidates dependent validation evidence. Select five accepted distinct tasks; fail honestly if fewer exist.

## CLI
Implemented: `reposmith version`, `check-env`, `inspect`, `generate` (`--improve-tests`, `--harbor`, `--avoid-existing`, `--max-waves`, `--max-calls`, `--resume`), `validate` (`--repeats`, `--keep-containers`), `mutate` (`--workers`, `--max-mutants`), `improve` (`--target-score`, `--max-iterations`, `--harbor`), `replay`, `report`, `export`.
