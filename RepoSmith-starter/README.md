# RepoSmith

**Generate. Challenge. Verify.**

RepoSmith is a proposed autonomous coding benchmark factory for Innodata Track 1. Its USP is proof-carrying benchmarks: each accepted task is accompanied by executable differential checks, adversarial test evidence and provenance. This starter kit contains planning documents, not a working implementation.

## Start here
1. Place original problem statement, evaluation rules, technical reports and example tasks in `docs/reference/`.
2. Open this directory in Antigravity. Read `AGENTS.md` and start with `START.md`.
3. Install Git, Python, Docker Desktop/WSL2 and (for UI later) Node.js. Obtain an approved runtime model API key if required; store locally, never in Git.
4. Create a separate GitHub repository for RepoSmith. Proposed upstream: https://github.com/pallets/click (confirm eligibility first). Proposed evaluator: https://www.harborframework.com/ (confirm exact version).

## Documents
- AGENTS.md: engineering contract
- REQUIREMENTS.md: traceability matrix and assumptions
- ARCHITECTURE.md: system design
- VALIDATION.md: acceptance gates
- SECURITY.md: trust boundaries
- PLAN.md: implementation sequence
- START.md: initial Antigravity prompt
- DEMO.md: demonstration and submission plan

No results have been measured yet. All implementation commands and metrics are targets until verified.
