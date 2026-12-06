# Validation Evidence & Claim-to-Artifact Index

Every quantitative figure, metric, and architectural claim presented in [`README.md`](./README.md) and [`docs/`](./docs/evaluation/benchmark-results.md) maps directly to persisted files in this repository. **No numbers were rounded optimistically or fabricated.**

## 1. Benchmark Package & Export Integrity

| Claim | Verified Value | Exact Persisted Evidence File |
|---|---|---|
| Accepted tasks exported | `5 / 5` (`pallets/click` `8.5.1`) | [`outputs/export/benchmark_manifest.json`](./outputs/export/benchmark_manifest.json) |
| Pinned commit SHA | `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` | Every `outputs/export/tasks/*/task.toml` |
| Harbor clean export verification | `5/5` passed in `639.947s` (`replay-20261205-192941-7e4c41`) | [`outputs/export/export_verification.json`](./outputs/export/export_verification.json) |
| Offline structural replay (`--no-harbor`) | `5/5` passed in `2.926s` (`replay-20261206-105151-3bdcad`) | Reproducible via `reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json` |
| Quality summary & metrics matrix | Mean mutation `0.9391 -> 1.0`, `17` F2P, `556/556` reg | [`outputs/export/benchmark_quality_report.json`](./outputs/export/benchmark_quality_report.json) & [`BENCHMARK_QUALITY_REPORT.md`](./outputs/export/BENCHMARK_QUALITY_REPORT.md) |
| Patch disjointness | `is_disjoint = true`, `overlapping_hunks = []` | [`outputs/export/export_verification.json`](./outputs/export/export_verification.json) |
| Max pairwise token Jaccard overlap | `0.156` (rounded report) / `0.157` (raw token matrix) | [`outputs/export/benchmark_quality_report.json`](./outputs/export/benchmark_quality_report.json) |
| Export zip archive | `62,954` bytes | [`outputs/reposmith-track1-benchmark.zip`](./outputs/reposmith-track1-benchmark.zip) |

## 2. Per-Task Verification Trails

| Task Slug | Harbor NOP / Oracle Logs (`0.0 -> 1.0`) | Mutation Report (`100%`) |
|---|---|---|
| `click-exception-structured-payload` | [`outputs/evidence/click-exception-structured-payload/`](./outputs/evidence/click-exception-structured-payload/val-20261205-192941-152a0c/) | [`imp-20261205-152408-728c5b`](./outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json) (`23/23` killed) |
| `context-persistent-state` | [`outputs/evidence/context-persistent-state/`](./outputs/evidence/context-persistent-state/val-20261205-193154-194f47/) | `3/3` killed (`4.173s`) |
| `param-type-resolution-fallback-hook` | [`outputs/evidence/param-type-resolution-fallback-hook/`](./outputs/evidence/param-type-resolution-fallback-hook/val-20261205-193403-9e13c6/) | `9/9` killed (`6.907s`) |
| `schema-introspection-descriptor-to-shellcomplete` | [`outputs/evidence/schema-introspection-descriptor-to-shellcomplete/`](./outputs/evidence/schema-introspection-descriptor-to-shellcomplete/val-20261205-193610-3425bb/) | `6/6` killed (`5.308s`) |
| `shell-completion-filtering-middleware` | [`outputs/evidence/shell-completion-filtering-middleware/`](./outputs/evidence/shell-completion-filtering-middleware/val-20261205-193817-306181/) | `4/4` killed (`3.886s`) |

## 3. Centerpiece Mutation Experiment (`imp-20261205-152408-728c5b`)

- **Artifact**: [`improvement_report.json`](./outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json)
- **Baseline**: `16/23` killed (`0.6957`), `7` surviving mutants (`mut-012-inco`, `mut-018-inco`, `mut-019-miss`, `mut-020-inco`, `mut-021-inco`, `mut-022-miss`, `mut-023-inco`), `0` invalid, `0` suspected_equivalent (after normalizing duplicate `ClickException.format_message` hunks and excluding `2` prior suspected-equivalent mutants).
- **Iteration 1**: `12.025s`, `3,533` tokens (`2,221` prompt + `1,312` completion) — REJECTED (`2/4` Oracle fail).
- **Iteration 2**: `13.151s`, `4,813` tokens (`3,541` prompt + `1,272` completion) — REJECTED (`3/4` Oracle fail).
- **Iteration 3**: `32.518s`, `4,895` tokens (`3,545` prompt + `1,350` completion) — ACCEPTED (`23/23` killed = `1.0000`, `0` survived).
- **Harbor Confirmation**: `207.8s`, NOP `[0.0]` / Oracle `[1.0]`. Total repair run: `265.681s`, `13,241` total tokens (`9,307` prompt + `3,934` completion).

## 4. Factory Run History & Failure Transparency

- **Run Manifests**: `16` run directories under [`outputs/runs/`](./outputs/runs/) (`76` candidate attempts: `7` run-level accepted, `65` rejected, `4` interrupted in `DISCOVERED`).
- **Cumulative API Usage**: `2,581,774` `spent_tokens`, `561` API calls, `62` cache hits. *(Run manifests aggregate total `spent_tokens`; prompt/completion split is recorded per-iteration in `TestImprovementReport` only.)*
- **Error Taxonomy**: See [`docs/evaluation/failure-analysis.md`](./docs/evaluation/failure-analysis.md) covering all `193` persisted failure events across checkpoints.

## 5. Software Quality & Pending Manual Artifacts

- **CI Pipeline**: [`.github/workflows/ci.yml`](./.github/workflows/ci.yml) (Commit `e2c6922` green on `quality-and-unit-tests` and `frontend-typecheck-and-build` in CI Run `47633429601`).
- **Live Screenshots**: Pending manual capture (`docs/assets/screenshots/`) because Chrome remote debugging is disabled on the build host (`DevToolsActivePort ENOENT`).
- **Walkthrough Video**: Pending final local screen recording by Team Penguins.
