# Implementation plan

Updated: 2026-12-06 (Phase 5 COMPLETE: FastAPI + SSE control plane, React/TS USP Proof Lab & Task Explorer, Offline Demo + Live Modes, and Docker Compose deployment verified)

| Phase | Deliverable | Exit gate | Status |
|---|---|---|---|
| 0 | Official documents and environment | Requirements sourced; Git/Python/Docker checked; approved repo and evaluator confirmed | **DONE** |
| 1 | Skeleton, CLI, upstream analysis | Clean pinned baseline, tests and structured repository map | **DONE** (17 modules, 113 APIs, 566 tests mapped, 25 RepoSmith tests passing) |
| 2 | One generated task | Frozen spec, isolated solution/test generation, bounded retries, actual official package | **DONE** (Multi-agent pipeline + Gemini verified; `task-03-cand-03` generated cleanly) |
| 3 | Verification and USP (incl. Phase 3.1 Adversarial Test Improvement) | Real baseline/oracle/Harbor, mutation testing & autonomous bounded repair loop for one task | **DONE** (`click-exception-structured-payload`: redundant shadowed `format_message` removed; `reposmith improve` lifted mutation score **69.57% → 100.00%** (`16→23/23` killed, `0` survived); final Harbor `0.25.0` `nop=[0.0]`, `oracle=[1.0]`, `556` CTRF regression passes; `49` unit tests pass) |
| 4 | Scale to five | Five distinct accepted packages, repeated runs, evidence, replay | **DONE** (`5/5` distinct accepted tasks across `click.exceptions`, `click.core`, `click.types`, `click.shell_completion`; `patch_disjointness=True`; `mean mutation=93.91% -> 100.00%`; live Harbor Docker replay `5/5` on `outputs/export/tasks/` (`nop=[0.0]`, `oracle=[1.0]`, `639.95s`); export zip + `REPLAY.md` + `BENCHMARK_QUALITY_REPORT.md` verified) |
| 5 | Production application & Docker deployment | FastAPI + SSE backend, React/TS dashboard, Demo + Live modes, multi-stage Docker Compose, security audit | **DONE** (`reposmith_app` running at `http://localhost:8050`, `5/5` tasks + `69.57% -> 100%` USP live, provider fallback & `openai` compat verified, all unit/API/lint/type checks passing) |
| 6 | Submission audit | Fresh clone, traceability, artifact review, demo and manual submission checklist | NOT STARTED |

## Phase 0 Evidence
- Official specs verified: `docs/reference/problem-statement.pdf` (p.1), `docs/reference/technical-report.pdf` (p.1–4). Traceability matrix in `REQUIREMENTS.md`.
- Tools verified: Git `2.55.0.windows.2`, Python `3.13.14`, Docker `29.8.1` (`linux x86_64`), Docker Compose `v5.5.1`, Node.js `v24.18.0`, Harbor `0.25.0`.
- Upstream baseline verified: `pallets/click` tag `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) in `workspaces/click`; baseline pytest `2350 passed, 108 skipped, 31000 deselected, 1 xfailed in 10.41s`.
- Quality checks verified: `ruff check reposmith tests` (pass), `mypy reposmith tests` (pass, 20 files), `pytest -v -m "not docker"` (19 passed).

## Priority and budget
P0 official compliance, real Harbor and five tasks. P1 mutation evidence, independent generation and provenance. P2 UI polish. Drop optional UI features before sacrificing core validation. Configurable token, candidate, time and retry limits; avoid unbounded loops. Measure actual usage and never fabricate estimates as measurements.

## Manual prerequisites / Next actions
- User creates `.env` from `.env.example` and supplies runtime LLM API key (`GEMINI_API_KEY` or permitted provider key) before Phase 2.
- Proceed to Phase 1: implement `reposmith/intelligence/` (Click AST symbol map, test discovery, existing-feature index) and `reposmith inspect`.
