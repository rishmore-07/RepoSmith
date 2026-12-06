# Hackathon Compliance Matrix

**Challenge**: Innodata AI Hackathon — **Track 1: Coding Task Factory**  
**Team**: **Team Penguins**  
**Target Reference Specs**: [`RepoSmith-starter/docs/reference/problem-statement.pdf`](./RepoSmith-starter/docs/reference/problem-statement.pdf) & [`technical-report.pdf`](./RepoSmith-starter/docs/reference/technical-report.pdf)

---

## Requirement Verification Matrix

| # | Track 1 Requirement | Status | Verification Evidence |
|---:|---|---|---|
| 1 | **Permitted Target Repository (`pallets/click` Python/pytest)** | **Verified** | All `5` tasks target `pallets/click` `8.5.1` pinned at 40-char SHA `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. *(Multi-repo Zod/jsoncpp support is noted honestly under Limitations below.)* |
| 2 | **Automated 1-Command Machine Generating 5 Distinct Feature Tasks** | **Verified** | `reposmith generate --max-tasks 5 --harbor --improve-tests` drives the multi-agent state machine; `5` distinct, disjoint tasks exported under [`outputs/export/tasks/`](./outputs/export/tasks/). |
| 3 | **Standard 5-Part Harbor Task Format** (`instruction.md`, `solution/`, `tests/`, `environment/`, `task.toml`) | **Verified** | Verified on all `5` packages via `reposmith replay` (`passed_count = 5/5`) and `tests/fail_to_pass.json` + `tests/pass_to_pass.json`. |
| 4 | **Harbor `0.25.x` Integration & Validation Matrix** (`nop -> 0.0`, `oracle -> 1.0`, regression guard) | **Verified** | Verified with official `harbor 0.25.0` CLI (`outputs/export/export_verification.json`: `5/5` passed, `556/556` upstream tests passing with `0` regressions). |
| 5 | **No Spec / Solution / Test Leakage** | **Verified** | Enforced architecturally (`TestAuthorContext` excludes `solution.patch`) and statically by `docker_guard.py` (blocks `COPY solution/`, `COPY tests/`, network access, secret env injection). |
| 6 | **Distinctness & Patch Disjointness** | **Verified** | `is_disjoint = true`, `overlapping_hunks = []`, maximum pairwise Jaccard token similarity = `0.156` (`benchmark_quality_report.json`). |
| 7 | **Mutation Testing Breaking Broken/Shallow Solutions (Strongly Recommended)** | **Verified** | Scoped AST mutation testing + bounded autonomous repair raised benchmark mean strict mutation score from `0.9391` to **`1.0000`** (`45/45` mutants killed across all 5 tasks). |
| 8 | **Security Scope (Zero Vulnerable/Malicious Tasks, Zero Network/Real Creds)** | **Verified** | `NetworkMode.NO_NETWORK`, non-root user, resource caps, `_sanitized_subprocess_env()`, and `test.sh` download blocks enforced via [`docker_guard.py`](./reposmith/sandbox/docker_guard.py). |
| 9 | **Declare All Models & Tools Used** | **Verified** | Models (`gemini/gemini-2.5-flash`, `gemini/gemini-3.1-flash-lite`) and tools (`Harbor 0.25.0`, `Pytest`, `Ruff`, `Mypy`, `Docker`, `FastAPI`, `React`) declared in docs and manifests. |
| 10 | **Technical Explanation & Reproducible Instructions** | **Verified** | Provided across [`README.md`](./README.md), [`docs/architecture/`](./docs/architecture/overview.md), [`docs/evaluation/`](./docs/evaluation/benchmark-results.md), [`VALIDATION_EVIDENCE.md`](./VALIDATION_EVIDENCE.md), and [`DEPLOY.md`](./DEPLOY.md). |
| 11 | **Walkthrough Demo Video & Live UI Screenshots** | **Pending** | Walkthrough video must be recorded by Team Penguins before final hackathon portal upload; live UI screenshots under `docs/assets/screenshots/` await manual host capture (`DevToolsActivePort ENOENT` blocked headless Chrome capture in build sandbox). |

## Honest Scope Clarification

- **Single Verified Target Repo**: Track 1 permits selecting from `pallets/click`, `colinhacks/zod`, or `open-source-parsers/jsoncpp`. Team Penguins validated the full 5-task export end-to-end against **`pallets/click` (`Python/pytest`)**. While Repository Intelligence includes modular hooks, JavaScript (`vitest`) and C++ (`ctest`) mutation/packaging runners are not yet implemented for `zod` or `jsoncpp`.
