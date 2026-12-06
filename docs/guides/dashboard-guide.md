# Web Dashboard Product Tour

The RepoSmith Web Control Plane (served at `http://localhost:8050` in Docker or `:5173` in Vite dev mode) provides an interactive engineering console backed directly by FastAPI endpoints ([`backend/app.py`](../../backend/app.py)) and Server-Sent Events (`/api/runs/{run_id}/stream`).

## Workspace Views (10 Pages)

1. **Overview**: Explains RepoSmith's 3-step pipeline (`Inspect & Specify -> Mutate & Repair -> Prove in Harbor`), displays live `5/5` benchmark readiness (`100%` mutation score, `17/17` F2P, `0` overlapping hunks), and provides Guided Demo navigation.
2. **Task Factory**: Launches live generation (`POST /api/runs/generate`) or replays pre-recorded demo runs (`POST /api/runs/demo`), streaming live candidate stages, retries, token budgets, and SSE execution logs.
3. **Proof Lab**: Deep-dives into `click-exception-structured-payload`'s bounded 3-iteration closed-loop experiment (`69.57% -> 100.00%`), letting reviewers inspect surviving AST mutants, rejected Iteration 1 & 2 patches, and the final Iteration 3 repair diff.
4. **Task Explorer**: Browse all five accepted benchmark tasks with `instruction.md`, `solution.patch`, `test_feature_*.py`, `task.toml`, Harbor CTRF counts, and one-click `.zip` package downloads.
5. **Repository Intelligence**: Triggers deterministic AST, dependency-graph, doc-inventory, and novelty analysis (`POST /api/inspect-repo`) on pinned repository clones.
6. **Run History**: Audits all 16 factory runs (`outputs/runs/`), token/call counters, accepted vs. rejected task manifests, and resume/cancel controls.
7. **Quality Reports**: Renders cross-task mutation coverage comparisons, regression integrity checks (`556/556`), and pairwise Jaccard similarity metrics.
8. **Benchmark Exports**: Inspects [`outputs/export/benchmark_manifest.json`](../../outputs/export/benchmark_manifest.json), triggers export integrity verification (`POST /api/export/verify`), and downloads [`outputs/reposmith-track1-benchmark.zip`](../../outputs/reposmith-track1-benchmark.zip) or Markdown quality reports.
9. **Settings**: Environment mode visibility (Safe Mode vs. Harbor container mode, pinned repo/SHA, token caps).
10. **Help & Documentation**: Concise architecture walkthrough, CLI cheatsheet, and quick-start references.

## Status of Live UI Screenshots (`docs/assets/screenshots/`)

> [!NOTE]
> Live headless browser capture could not run automatically in this build environment because Google Chrome remote debugging is disabled on the host (`DevToolsActivePort ENOENT`). Rather than fabricating or mocking UI screenshots, `docs/assets/screenshots/` intentionally waits for manual capture from a local browser session at `http://localhost:8050`.

To add live screenshots after verifying locally at `http://localhost:8050`:
1. Capture dark- and light-mode PNG screenshots of Overview, Proof Lab, Task Explorer, and Benchmark Exports into `docs/assets/screenshots/` (e.g., `overview.png`, `proof-lab.png`, `task-explorer.png`).
2. Embed them in `README.md` and this guide once saved.
