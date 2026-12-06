# Performance, Execution Timing & API Telemetry

Every metric below is extracted directly from persisted files under [`outputs/runs/`](../../outputs/runs/), [`outputs/export/benchmark_quality_report.json`](../../outputs/export/benchmark_quality_report.json), [`outputs/export/export_verification.json`](../../outputs/export/export_verification.json), and [`outputs/evidence/`](../../outputs/evidence/).

## Per-Task Timing Breakdown

![Per-Task Performance Breakdown](../assets/charts/benchmark-performance.svg)

| Task Slug | Primary Model | Mutation Test Time | Harbor Task Validation | Clean Export Replay (`-k 1`) |
|---|---|---:|---:|---:|
| `click-exception-structured-payload` | `gemini/gemini-2.5-flash` | `4.19s` baseline (+`265.68s` total 3-iter repair + Harbor) | `207.80s` (inside repair gate) | `132.38s` |
| `context-persistent-state` | `gemini/gemini-3.1-flash-lite` | `4.17s` | `137.01s` | `129.66s` |
| `param-type-resolution-fallback-hook` | `gemini/gemini-2.5-flash` | `6.91s` | `149.02s` | `126.80s` |
| `schema-introspection-descriptor-to-shellcomplete` | `gemini/gemini-2.5-flash` | `5.31s` | `204.41s` | `126.50s` |
| `shell-completion-filtering-middleware` | `gemini/gemini-2.5-flash` | `3.89s` | `233.84s` | `124.55s` |

- **Total End-to-End Clean Export Verification (`replay-20261205-192941-7e4c41`)**: **`639.95s`** (~10.7 minutes) for sequential Harbor Docker NOP + Oracle trials across all `5` tasks.
- **Offline Structural & Patch-Independence Replay (`replay-20261206-105151-3bdcad`, `--no-harbor`)**: **`2.93s`** across all `5` exported tasks.

## Cumulative 16-Run Campaign Telemetry

Summing across all `16` non-overlapping manifests in [`outputs/runs/`](../../outputs/runs/):

| Metric | Value | Notes |
|---|---:|---|
| **Recorded Factory Runs** | `16` | Covers exploratory tuning, quota recovery runs, and final task generation |
| **Candidate Tasks Attempted** | `76` | `7` run-level accepted, `65` rejected, `4` interrupted (`DISCOVERED`) |
| **Total Campaign `spent_tokens`** | `2,581,774` | Cumulative across all `16` run manifests |
| **Total LLM API Calls** | `561` | Multi-agent generation, diagnostic retries, and validation |
| **LLM Disk Cache Hits** | `62` | Exact-prompt cache reuse via [`reposmith/providers/cache.py`](../../reposmith/providers/cache.py) |

### Honest Reporting Note on Input vs. Output Token Split

- Detailed **prompt vs. completion breakdown** (`9,307` prompt + `3,934` completion = `13,241` total tokens) is persisted inside `TestImprovementReport` ([`improvement_report.json`](../../outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json)).
- By contrast, run-level `TokenBudget` objects in `outputs/runs/*/manifest.json` store aggregated `spent_tokens` and `spent_calls` without splitting prompt vs. completion tokens per stage. Total campaign token cost is therefore reported transparently as total `spent_tokens` (`2,581,774`).

## Declared Model Provenance

In accordance with Innodata AI Hackathon Track 1 rules:

- `gemini/gemini-2.5-flash` — primary task generation, repair loop (`click-exception-structured-payload`), and feature/test authoring on Tasks 1, 3, 4, and 5.
- `gemini/gemini-3.1-flash-lite` — generation & verification on Task 2 (`context-persistent-state`, run `run-20261205-192329-4c737c`: `65,830` total run tokens across `17` API calls, accepted `1/2`).
- Deterministic non-LLM subsystems (`ast`, `dependency_graph`, `novelty`, `mutation` AST transforms, `HarborRunner`, and `docker_guard`) require **zero LLM calls** and cost `0` tokens on replay or export verification.
