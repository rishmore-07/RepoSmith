# RepoSmith Engineering Progress

Last updated: 2026-12-06

## Phase Summary
| Phase | Status | Gate Summary |
|---|---|---|
| Phase 0 — Official specs, environment, baseline, skeleton | **COMPLETE** | Official specs verified; `pallets/click` `8.5.1` baseline passing (`2350 passed`); Harbor `0.25.0` & Docker `29.8.1` verified; Python package + CI + unit tests passing. |
| Phase 1 — Upstream intelligence & repository map | **COMPLETE** | Git pinning + isolated worktrees, AST symbol/signature/API extraction, dependency graph & components, test mapping, doc/feature inventory, bounded retrieval, novelty checker, opportunity discovery, commit-SHA cache, and `reposmith inspect` verified against `workspaces/click`. |
| Phase 2 — Controlled multi-agent factory & vertical slice | **COMPLETE** | LLM provider abstraction (`gemini/gemini-2.5-flash`), 8 logical agents with strict solution/test isolation, typed state machine, checkpoints/cancellation, diversity gate, and autonomous Click task generation pipeline. |
| Phase 3 & 3.1 — Isolated execution, Harbor E2E, AST mutation & autonomous test repair USP | **COMPLETE** | Windows subprocess/telemetry fixes verified; `click-exception-structured-payload` cleaned (`format_message` duplicate removed); `reposmith improve` lifted mutation score from **69.57% → 100.00%** (`16/23 → 23/23` killed, `0` survived); Harbor `0.25.0` verified (`nop=[0.0]`, `oracle=[1.0]`, `556` CTRF regression pass). |
| Phase 4 — Scale to five diverse tasks, cross-task replay & export | **COMPLETE** | **5/5 accepted disjoint tasks** (`click.exceptions`, `click.core`, `click.types`, `click.shell_completion`); `mean mutation=93.91% → 100.00%`; AST symbol-aware editing (`replace_symbol`/`insert_method`/`insert_after_symbol`/`append_module`) + atomic rollback eliminated snippet failures; live Harbor `0.25.0` replay on `outputs/export/tasks/` passed **5/5** (`nop=[0.0]`, `oracle=[1.0]`, `639.95s`); `benchmark_manifest.json`, `BENCHMARK_QUALITY_REPORT.md`, `REPLAY.md`, and `outputs/reposmith-track1-benchmark.zip` verified. |
| Phase 5 — Production application, Docker deployment & finalization | **COMPLETE** | Multi-stage `Dockerfile` + non-root `docker-compose.yml` (`reposmith_app` live at `http://localhost:8050`); FastAPI backend + SSE log streaming + React/TypeScript UI exposing USP Proof Lab (`69.57% → 100.00%`), Task Explorer (`5/5`), Live Factory & Offline Demo Mode, Repo Intel, Quality Report & ZIP download; explicit `REPOSMITH_LLM_FALLBACK_MODEL`, `OpenAICompatibleProvider`, and per-task model provenance added. |
| Phase 6 — Submission audit & demo | NOT STARTED | Final submission checklist ready for manual user review. |

## Phase 4 — Multi-Task Generation, Cross-Task Replay & Verified Benchmark Export
1. **Verified Accepted Task Suite (`5/5`, Pinned `pallets/click` @ `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`)**:
   - All five tasks independently apply against clean `cf19179`, have **zero overlapping hunks** (`patch_disjointness.is_disjoint = True`, max pairwise spec Jaccard `0.156`), pass `harbor lint` + security audits with `0` findings, achieve `100.00%` AST mutation kill rate, and passed fresh Harbor `0.25.0` Docker validation on their **exported copies** (`outputs/export/tasks/`):

   | Task Slug | Module | Patch | Feature Tests | Mutation Before → After | Export Harbor NOP / Oracle | Export Replay Duration |
   |---|---|---:|---:|---:|---|---|
   | `click-exception-structured-payload` | `click.exceptions` | +24/-0 | 4/4 | 69.57% → 100.00% (23/0) | `[0.0]` / `[1.0]` (`556` reg) | `132.38s` |
   | `context-persistent-state` | `click.core` | +11/-0 | 3/3 | 100.00% → 100.00% (3/0) | `[0.0]` / `[1.0]` (`556` reg) | `129.66s` |
   | `param-type-resolution-fallback-hook` | `click.types` | +12/-0 | 5/5 | 100.00% → 100.00% (9/0) | `[0.0]` / `[1.0]` (`556` reg) | `126.81s` |
   | `schema-introspection-descriptor-to-shellcomplete` | `click.shell_completion` | +26/-0 | 2/2 | 100.00% → 100.00% (6/0) | `[0.0]` / `[1.0]` (`556` reg) | `126.54s` |
   | `shell-completion-filtering-middleware` | `click.shell_completion` | +19/-0 | 3/3 | 100.00% → 100.00% (4/0) | `[0.0]` / `[1.0]` (`556` reg) | `124.55s` |

2. **Reliability Hardening Implemented During Phase 4 Recovery**:
   - **AST Symbol-Aware Editing & Atomic Rollback** (`reposmith/agents/contracts.py`, `worktree_ops.py`, `solution_engineer.py`): Replaced fragile text-snippet matching with AST line-span resolution (`replace_symbol`, `insert_after_symbol`, `insert_method`, `append_module`), pre-execution `ast.parse` syntax + `git apply --check` validation, and atomic snapshot rollback on any error.
   - **Fast Differential Short-Circuit & Same-Run Deduplication** (`verification_coordinator.py`, `orchestrator.py`): Short-circuits expensive `2,350`-test regression runs when feature tests already fail baseline/oracle invariants, tracks rejected fingerprints & covered modules across waves, and streams live `[llm]` / `[patch]` / `[diff-val]` / `[retry]` / Harbor logs.
   - **Quota & Model Transparency**: Tasks #1–#4 used `gemini/gemini-2.5-flash`; after hitting the Google free-tier `500` RPD cap reported on `gemini-3.5-flash-lite` for that endpoint, Task #5 (`context-persistent-state`, run `run-20261205-192329-4c737c`) was autonomously generated using `REPOSMITH_LLM_MODEL=gemini/gemini-3.1-flash-lite` (`1` wave, `65,830` tokens, `17` API calls, attempt 1/1). Note `benchmark_manifest.json` lists the default settings model (`gemini/gemini-2.5-flash`), and per-task token numbers in `BENCHMARK_QUALITY_REPORT.md` reflect repair-loop tokens (`0` when initial mutation score was already `100.00%`).

3. **Benchmark Replay, Reports & Export Artifacts**:
   - `reposmith replay --harbor --repeats 1 --skip-unchanged` (`outputs/evidence/benchmark/replay-20261205-192924-60f8e2/replay_report.json`): `5/5` passed, `disjoint_patches=True`.
   - `reposmith export --verify --verify-harbor --repeats 1 --archive` (`replay-20261205-192941-7e4c41`, `639.95s` total Harbor Docker verification on exported copies):
     - `outputs/export/benchmark_manifest.json`
     - `outputs/export/benchmark_quality_report.json` & `outputs/export/BENCHMARK_QUALITY_REPORT.md`
     - `outputs/export/REPLAY.md` & `outputs/export/export_verification.json`
     - `outputs/reposmith-track1-benchmark.zip`

4. **Documented Limitations**:
   - `31,000` upstream `@pytest.mark.stress` tests in `tests/test_stream_lifecycle.py` remain deselected per Click's `pyproject.toml` (`addopts = "-m 'not stress'"`); inside Harbor Linux containers `pytest-json-ctrf` maps parametrized tests to `562` report entries (`556` passed, `6` Windows-only skipped).
   - Two of the five tasks modify disjoint hunks inside `src/click/shell_completion.py` (while remaining three touch `exceptions.py`, `core.py`, `types.py`).
   - Free-tier Gemini RPD limits constrained model selection during Task #5 (`gemini-3.1-flash-lite` used via `REPOSMITH_LLM_MODEL` override).

## Phase 3.1 — Autonomous Adversarial Test Improvement (`reposmith improve`)
1. **Architecture & Reusable Components**:
   - **Gap Diagnosis & Schema Summary** (`reposmith/agents/test_repair_agent.py`): `analyze_mutation_gaps()` inspects `mutation_report.json` + surviving `.patch` files; `summarize_public_patch_contract()` extracts per-branch public dictionary keys & `if/elif` branch conditions from diff AST without leaking raw mutant source code.
   - **AdversarialTestRepairAgent** (`reposmith/agents/test_repair_agent.py`): Generates targeted behavioral test improvements via `ProviderClient` (`gemini/gemini-2.5-flash`) grounded in `instruction.md` and public Click APIs, passing previous rejected draft + failure feedback cleanly on retries (`max 3` iterations).
   - **Reusable Bounded Pipeline** (`reposmith/pipeline/test_improvement.py` → `TestImprovementPipeline`, CLI `reposmith improve`, wired optionally into `TaskFactoryPipeline.run(improve_tests=True)`):
     - Enforces fast differential verification in isolated `git archive` sandboxes (every test must fail on unsolved NOP baseline and pass on patched Oracle) before burning mutation runs or Harbor Docker builds.
     - Persists `improvement_report.json`, before/after `mutation_report.json`, `test_improvement.patch`, and final Harbor `manifest.json`.
2. **Redundant Solution Cleanup & Scope Precision**:
   - Removed the redundant shadowed `ClickException.format_message` copy from `outputs/tasks/click-exception-structured-payload/solution/solution.patch` and regenerated exact diff hunks cleanly via `git diff` (sha256: `8b0efcf4142b98082ef4b77e9eabae7da908a6f124740aaf4377b25da315bf55`), eliminating both artificial `suspected_equivalent` mutants cleanly.
   - Upgraded `MutationRunner` (`reposmith/validation/mutation.py`) with `compute_exact_added_lines()` (`difflib.SequenceMatcher` comparing actual pre-patch vs post-patch sources) so hunk offset shifts can never leak mutations into unrelated upstream code.
3. **Verified End-to-End Improvement on `click-exception-structured-payload` (`imp-20261205-152408-728c5b`)**:
   - **Command**: `.venv\Scripts\reposmith.exe improve outputs\tasks\click-exception-structured-payload --target-score 0.90 --max-iterations 3 --workers 4 --max-mutants 30 --mutation-report outputs\evidence\click-exception-structured-payload\mutation\mut-20261205-151642-55d7ea\mutation_report.json --harbor --harbor-repeats 1`
   - **Before** (`mut-20261205-151642-55d7ea`): `69.57%` (`16` killed, `7` survived, `0` invalid, `0` timed out, `0` equivalent).
   - **Iterations (`3/3` bounded, `13,241` total tokens)**:
     - Iter 1 (`12.025s`, `3,533` tokens): caught tuple vs list assertion on `BadParameter(..., param_hint=("--count", "-c"))` in differential Oracle check (no stale mutation run executed).
     - Iter 2 (`13.151s`, `4,813` tokens): caught invalid `command_path == dummy.name` expectation on root `click.Context(dummy)` (`""`).
     - Iter 3 (`32.518s`, `4,895` tokens): passed all differential checks (`4/4` baseline fail, `4/4` oracle pass), re-ran mutation suite → **23/23 mutants killed (`100.00%`)**, `0` survived!
   - **Strengthened Behavioral Coverage** (`tests/test_feature_click_exception_structured_payload.py`, diff saved at `outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/test_improvement.patch`):
     - `UsageError.to_dict`: checks both `ctx=None` (`"command_path" not in d`) and valid `ctx` (`"command_path" in d`).
     - `BadParameter.to_dict`: verifies exact `param_hint` string, non-string sequence `("--count", "-c") -> ["--count", "-c"]`, `param_hint=None` fallback to `param_name == param.name`, and both `None`.
   - **Final Real Harbor `0.25.0` Validation (`val-20261205-152506-f99eb9`, `207.8s`)**:
     - NOP (`click-exception-structured-paylo__Siv98pr`): `reward=0.0`, `feature=0/4`, `regression_passed=556`, `regression_failed=0`, `exception=none`.
     - Oracle (`click-exception-structured-paylo__JujvsQZ`): `reward=1.0`, `feature=4/4`, `regression_passed=556`, `regression_failed=0`, `exception=none`.
     - Evidence: `outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json` & `outputs/evidence/click-exception-structured-payload/val-20261205-152506-f99eb9/manifest.json`.

## Previous Phase 3 Harbor Infrastructure & Audit Evidence
- Retained 4 minimal diagnostic Harbor containers (`smoke-check__sgqhgah__*`: `f94d4875a7b2`, `a1714abf2745`, `dc614c0d8827`, `3d12a4da7823`, `Exited`) with live `docker events` trace; `--keep-containers` flag exposed on `reposmith validate`.
- `HARBOR_TELEMETRY=0` + `CREATE_NO_WINDOW` (`reposmith/sandbox/subprocess_utils.py`) resolved all `0x800700e8` terminal pop-ups and `WinError 206` deep-path errors.
- Upstream test reconciliation verified: `31,000` deselected tests come from `workspaces/click/pyproject.toml` `addopts = "-m 'not stress'"` (`tests/test_stream_lifecycle.py`); `2,434` pytest passes map to `556` CTRF entries (`562` unique base functions minus `6` skipped on Linux).
- `.venv\Scripts\pytest.exe -v -m docker`: `1 passed, 42 deselected in 245.41s`.

## Final Post-Edit Quality Gates Verified (Phase 4)
- `.venv\Scripts\ruff.exe check reposmith tests`: `All checks passed!`
- `.venv\Scripts\mypy.exe reposmith tests`: `Success: no issues found in 63 source files`
- `.venv\Scripts\pytest.exe -v -m "not docker"`: `52 passed, 1 deselected, 2 warnings in 55.21s` (`test_harbor_end_to_end` deselected via `-m "not docker"`; Phase 4 export verified all 5 tasks live in Harbor Docker separately in `replay-20261205-192941-7e4c41`)
- `.venv\Scripts\harbor.exe lint` on all 5 `outputs/export/tasks/*`: `[]` (0 findings)
- `outputs/export/export_verification.json`: `5/5` passed, `security_findings=[]`, `is_disjoint=True`, `nop=[0.0]`, `oracle=[1.0]` (`639.95s`)
- `outputs/reposmith-track1-benchmark.zip`: verified present
- `git -C workspaces\click status --short` & `worktree list`: pristine `cf19179 (detached HEAD)`

## Final Post-Edit Quality Gates Verified (Phase 5)
- `.venv\Scripts\ruff.exe check reposmith backend tests`: `All checks passed!`
- `.venv\Scripts\mypy.exe reposmith backend tests`: `Success: no issues found in 69 source files`
- `npm.cmd --prefix frontend run build`: `tsc -b && vite build` clean (`35` modules, `dist/index.html`, `258.53 kB` JS, `6.84 kB` CSS in `1.99s`)
- `outputs/reposmith-track1-benchmark.zip` archive hygiene audit: `75` entries, `62,954` bytes, `0` secrets/caches
- `.venv\Scripts\reposmith.exe replay --tasks-dir outputs\export\tasks --no-harbor`: `5/5` passed, `disjoint_patches=True` (`2.78s`)
- Docker Desktop container (`reposmith_app`, `reposmith-app:0.1.0` at `http://localhost:8050`): verified `Up (healthy)`, React UI `200`, `/api/overview` `5/5` tasks + USP `0.6957 -> 1.0` (`16/23 -> 23/23`), offline Demo run `completed` (`5/5`), ZIP download `200` (`62,954` bytes). (Note: Docker Desktop closed on the host during a system restart at `20:18 IST`, so post-restart `.venv\Scripts\pytest.exe -v -m "not docker"` reported `54 passed, 1 failed (test_cli_check_env_runs: Docker daemon offline), 1 deselected`.)
- `git -C workspaces\click status --short` & `worktree list`: pristine `cf19179 (detached HEAD)`
