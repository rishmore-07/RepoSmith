<p align="center">
  <img src="docs/assets/banner.svg" alt="RepoSmith — Don't just generate coding tasks. Prove that they work." width="100%" />
</p>

<p align="center">
  <a href="https://github.com/rishmore-07/RepoSmith/actions/workflows/ci.yml">
    <img src="https://github.com/rishmore-07/RepoSmith/actions/workflows/ci.yml/badge.svg?branch=master" alt="RepoSmith CI" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.11%2B%20%7C%203.13-3776AB?logo=python&logoColor=white" alt="Python 3.11+ | 3.13" />
  <img src="https://img.shields.io/badge/Harbor-0.25.0-0EA5E9" alt="Harbor 0.25.0" />
  <img src="https://img.shields.io/badge/Strict_Mutation-100%25_(45%2F45)-10B981" alt="Strict Mutation Score 100%" />
  <img src="https://img.shields.io/badge/Innodata_Hackathon-Track_1_•_Team_Penguins-1E293B" alt="Innodata AI Hackathon Track 1 - Team Penguins" />
</p>

<h3 align="center">Don't just generate coding tasks. Prove that they work.</h3>

<p align="center">
  An AI-powered, self-improving coding task factory that transforms real open-source repositories into independently validated, adversarially mutation-tested Harbor benchmark packages.<br/>
  <strong>Team Penguins</strong> &bull; Innodata AI Hackathon &bull; Track 1 &mdash; Coding Task Factory
</p>

---

## Quick Verification Snapshot

Every headline figure below traces directly to persisted JSON manifests and Harbor trial logs indexed in [`VALIDATION_EVIDENCE.md`](./VALIDATION_EVIDENCE.md):

| Benchmark Metric | Verified Result |
|---|---|
| **Target Repository & Commit** | `pallets/click` `8.5.1` @ `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| **Harbor Exported Tasks (`0.25.0`)** | **`5 / 5` Verified** (`NOP = 0.0`, `Oracle = 1.0`, `556 / 556` regressions passing per task) |
| **Centerpiece Test Repair Experiment** | **`69.57% -> 100.00%`** (`16/23 -> 23/23` AST mutants killed in 3 bounded iterations) |
| **Benchmark Mean Mutation Score** | **`0.9391 -> 1.0000`** (`45 / 45` scoped AST mutants killed, `0` excluded) |
| **Diversity & Patch Disjointness** | **`is_disjoint = true`**, `0` overlapping hunks, max pairwise Jaccard overlap **`0.156`** |
| **Verification Replay Times** | `2.93s` offline structural check (`--no-harbor`) / `639.95s` full 5-task Harbor Docker replay |

---

## Watch the Demo & Live Dashboard

> [!NOTE]
> **Walkthrough Video & Live UI Screenshots Status**: The containerized React/FastAPI Web Control Plane runs live at `http://localhost:8050` via `docker compose up -d` ([Quick Start](#-quick-start--installation)). Live browser screenshots (`docs/assets/screenshots/`) and the Team Penguins hackathon walkthrough recording are awaiting manual capture from the host because Chrome remote debugging is disabled inside this build environment (`DevToolsActivePort ENOENT`). **No placeholder screenshots or fabricated video metrics are included.**

- Launch interactive UI (`10` workspace views including **Proof Lab**, **Task Explorer**, **Task Factory**, and **Benchmark Exports**): see [Dashboard Product Tour](./docs/guides/dashboard-guide.md).

---

## RepoSmith in 30 Seconds

1. **Deterministic Intelligence First**: Parses target repositories at a pinned 40-char SHA into an AST symbol table, import graph, doc inventory, test-convention map, and novelty filter before touching an LLM.
2. **Leak-Free Role Isolation**: Separates `Architect`, `Critic`, `Specification`, `SolutionEngineer`, and `TestEngineer` via typed Pydantic contracts—so tests derive from the frozen spec, never by peeking at `solution.patch`.
3. **Adversarial AST Mutation & Closed-Loop Repair**: Injects synthetic bugs directly into `solution.patch` hunks to expose weak tests that pass `Oracle = 1.0`, then runs a bounded 3-iteration repair loop gated by differential verification.
4. **Harbor `0.25.0` Container Proof & Export**: Verifies `nop -> 0.0` (baseline fails new feature tests) and `oracle -> 1.0` (solution passes feature + all `556` Click tests) inside isolated `NO_NETWORK` containers, outputting a reproducible `.zip` archive (`62,954` bytes).

---

## Judge's Evaluation Guide

Choose your inspection path without spending LLM API tokens unless running live generation:

| Review Depth | Time | Commands / Entrypoints |
|---|---:|---|
| **Fast Check (Zero Docker, Zero LLM)** | `2 min` | `reposmith check-env && reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json` |
| **Interactive & Mutation Proof** | `10 min` | `docker compose up -d` -> inspect `http://localhost:8050` **Proof Lab** + run `reposmith mutate outputs/export/tasks/click-exception-structured-payload` |
| **Full Independent Harbor Proof** | `30 min` | `reposmith replay --tasks-dir outputs/export/tasks --harbor --repeats 1` (re-runs all `5` container NOP/Oracle pairs) |
| **Compliance & Claim Audit** | `Deep` | [`HACKATHON_COMPLIANCE.md`](./HACKATHON_COMPLIANCE.md) &bull; [`VALIDATION_EVIDENCE.md`](./VALIDATION_EVIDENCE.md) &bull; [`docs/guides/judge-guide.md`](./docs/guides/judge-guide.md) |

---

## Problem Statement & What Makes RepoSmith Different

Automated benchmark generators routinely claim *"valid"* coding tasks solely because tests fail on baseline (`NOP = 0.0`) and pass on a reference solution (`Oracle = 1.0`). In practice, **shallow tests game binary rewards**: assertions checking only `isinstance(payload, dict)` or key presence score `1.0` in Harbor while accepting broken or incomplete agent patches.

RepoSmith solves both halves of the problem:

- **Prevents Spec/Test Leakage**: `TestEngineer` receives `TestAuthorContext` (the immutable `TaskSpec` + repo test conventions), strictly stripped of `solution.patch`; `docker_guard.py` blocks `COPY tests/`, `COPY solution/`, network egress, and secret leakage statically.
- **Breaks Shallow Tests via AST Mutation**: `reposmith mutate` mutates **only AST statements introduced by `solution.patch`** across 5 fault classes (`boundary_error`, `incorrect_condition`, `incorrect_return`, `missing_logic`, `incomplete_implementation`).
- **Prevents Repair Corruption via Differential Gating**: During closed-loop improvement, candidate test patches must first pass local NOP (`0.0`) + Oracle (`1.0`) before mutation re-evaluation—rejecting hallucinated assertions cleanly (Iterations 1 & 2 below).

---

## End-to-End Pipeline & System Architecture

```mermaid
flowchart LR
    REPO["Pinned Upstream Repo (click @ cf19179e)"] --> INTEL["Repository Intelligence (AST + Deps + Novelty Cache)"]
    INTEL --> SPEC["Architect + Critic + Frozen TaskSpec"]
    SPEC --> SOL["SolutionEngineer (AST Edit Ops)"]
    SPEC --> TST["TestEngineer (Blind to solution.patch)"]
    SOL --> GATE{"Local Differential + docker_guard"}
    TST --> GATE
    GATE -->|"NOP > 0 or Oracle < 1 or Reg Fail"| REJECT["Rejected / Retry Checkpoint"]
    GATE -->|"NOP=0.0 & Oracle=1.0"| MUT["Scoped AST Mutation Engine"]
    MUT -->|"Score < 0.90"| REPAIR["Bounded 3-Iter Closed-Loop Repair"]
    REPAIR -->|"Differential Gate"| MUT
    MUT -->|"Score >= 0.90"| HARBOR["Harbor 0.25.0 Container NOP + Oracle"]
    HARBOR -->|"Reward 0.0 -> 1.0"| EXPORT["Verified Export Archive (.zip)"]
```

### Multi-Agent Isolation & High-Level Topology

<p align="center">
  <img src="docs/assets/diagrams/architecture-high-level.svg" alt="RepoSmith High-Level Architecture" width="100%" />
</p>

<details>
<summary><strong>Explore Detailed Pipeline, Multi-Agent Boundaries &amp; Deployment Diagrams (SVG)</strong></summary>

1. **Task Generation State Machine**: [`docs/assets/diagrams/task-generation-flow.svg`](./docs/assets/diagrams/task-generation-flow.svg) — `DISCOVERED -> SPECIFIED -> ARTIFACTS_READY -> VALIDATING -> ACCEPTED/REJECTED`.
2. **Multi-Agent Isolation Contracts**: [`docs/assets/diagrams/multi-agent-boundaries.svg`](./docs/assets/diagrams/multi-agent-boundaries.svg) — Pydantic separation preventing spec/patch leakage.
3. **Full System Architecture**: [`docs/assets/diagrams/system-architecture-detailed.svg`](./docs/assets/diagrams/system-architecture-detailed.svg) — Intelligence, Pipeline, Validation, Sandbox, FastAPI, and React UI.

See modular deep dives in [`docs/architecture/`](./docs/architecture/overview.md).

</details>

---

## Anatomy of a Generated Harbor Task

Each accepted task exports as a self-contained Harbor `0.25.0` package containing zero test/solution leakage (`docker_guard` verified):

```text
outputs/export/tasks/click-exception-structured-payload/
├── task.toml                              # Pinned base_commit cf19179e, NO_NETWORK, non-root agent, CPU/RAM caps
├── instruction.md                         # Clean user-facing specification (derived from frozen TaskSpec)
├── environment/
│   └── Dockerfile                         # Isolated Python runtime at pinned Click commit
├── solution/
│   ├── solve.sh                           # Applies solution.patch deterministically for Oracle trials
│   └── solution.patch                     # Minimal +24/-0 AST-verified diff in src/click/exceptions.py
└── tests/
    ├── test.sh                            # Runs feature + 556 Click regression tests (strict regression -> 0.0 override)
    ├── fail_to_pass.json                  # Exact 4 F2P nodeids
    ├── pass_to_pass.json                  # Upstream regression manifest
    └── test_feature_click_exception_structured_payload.py
```

---

## Quality Gates & Centerpiece Mutation Proof (`69.57% -> 100.00%`)

<p align="center">
  <img src="docs/assets/diagrams/quality-gates.svg" alt="RepoSmith Verification Gates" width="100%" />
</p>

### How AST Mutation Caught a `1.0` Harbor False-Confidence Blind Spot

On Task 1 (**`click-exception-structured-payload`**, experiment [`imp-20261205-152408-728c5b`](./outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json)), the initial generated tests **already passed Harbor NOP (`0.0`) and Oracle (`1.0`)**. However, scoped AST mutation (`23` mutants after normalizing `ClickException.format_message` diff scope and excluding `2` prior suspected-equivalent transforms) exposed **`7` surviving mutants (`69.57%` strict score)**—all inside `BadParameter.to_dict()`:

- **`mut-012-inco` / `mut-018-inco` / `mut-019-miss` (L161–L162)**: Negated or inverted `self.param_hint is not None` and dropped `param_hint` serialization.
- **`mut-020-inco` / `mut-021-inco` / `mut-022-miss` (L167–L168)**: Negated or inverted `self.param is not None` and omitted `param` name assignment.
- **`mut-023-inco` (L164)**: Dropped logical `not` on `isinstance(self.param_hint, str)` sequence normalization.

<p align="center">
  <img src="docs/assets/charts/mutation-matrix.svg" alt="23-Mutant Matrix Before vs After Repair" width="100%" />
</p>

### Why Differential Gating Rejects Broken Repair Iterations

Instead of blindly accepting repair drafts, `TestImprovementPipeline` validates each iteration against `NOP = 0.0` and `Oracle = 1.0` **before** re-running mutation testing:

1. **Iteration 1 (`12.03s`, `3,533` tokens)**: Proposed tuple expectation for `param_hint=("--count", "-c")` vs. normalized representation &rarr; **REJECTED (`2/4` Oracle fail)**.
2. **Iteration 2 (`13.15s`, `4,813` tokens)**: Assumed non-empty `command_path` on root Context &rarr; **REJECTED (`3/4` Oracle fail)**.
3. **Iteration 3 (`32.52s`, `4,895` tokens)**: Exercised all `BadParameter.to_dict()` negative/sequence/option paths cleanly &rarr; **ACCEPTED (`4/4` Oracle pass, `23/23` mutants killed = `100.00%`)**, confirmed by final Harbor `nop`/`oracle` validation (`207.8s`, `13,241` total repair tokens = `9,307` prompt + `3,934` completion, `265.68s` total run).

<p align="center">
  <img src="docs/assets/charts/repair-timeline.svg" alt="Closed-Loop Test Repair Timeline" width="100%" />
</p>

<p align="center">
  <img src="docs/assets/diagrams/harbor-nop-oracle.svg" alt="Harbor 0.25.0 NOP vs Oracle Validation" width="100%" />
</p>

---

## Five-Task Benchmark Results (`pallets/click` `8.5.1`)

All five exported tasks under [`outputs/export/tasks/`](./outputs/export/tasks/) pass isolated **Harbor `0.25.0`** container verification, kill `100%` of scoped AST mutants (`45/45`), introduce `0` regressions across Click's `556`-test suite, and apply cleanly with zero overlapping hunks (`is_disjoint = true`):

| # | Task Slug | Module & File | Diff | F2P | Reg Pass/Fail | NOP &rarr; Oracle | Mutation (Before &rarr; After) | Export Replay |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 1 | `click-exception-structured-payload` | [`click.exceptions`](outputs/export/tasks/click-exception-structured-payload/solution/solution.patch) | `+24/-0` | `4/4` | `556 / 0` | `0.0 -> 1.0` | `0.6957 -> 1.0` (`23/23`) | `132.38s` |
| 2 | `context-persistent-state` | [`click.core`](outputs/export/tasks/context-persistent-state/solution/solution.patch) | `+11/-0` | `3/3` | `556 / 0` | `0.0 -> 1.0` | `1.0 -> 1.0` (`3/3`) | `129.66s` |
| 3 | `param-type-resolution-fallback-hook` | [`click.types`](outputs/export/tasks/param-type-resolution-fallback-hook/solution/solution.patch) | `+12/-0` | `5/5` | `556 / 0` | `0.0 -> 1.0` | `1.0 -> 1.0` (`9/9`) | `126.80s` |
| 4 | `schema-introspection-descriptor-to-shellcomplete` | [`click.shell_completion`](outputs/export/tasks/schema-introspection-descriptor-to-shellcomplete/solution/solution.patch) | `+26/-0` | `2/2` | `556 / 0` | `0.0 -> 1.0` | `1.0 -> 1.0` (`6/6`) | `126.50s` |
| 5 | `shell-completion-filtering-middleware` | [`click.shell_completion`](outputs/export/tasks/shell-completion-filtering-middleware/solution/solution.patch) | `+19/-0` | `3/3` | `556 / 0` | `0.0 -> 1.0` | `1.0 -> 1.0` (`4/4`) | `124.55s` |

<p align="center">
  <img src="docs/assets/charts/benchmark-quality-heatmap.svg" alt="Benchmark Quality Heatmap Across All 5 Tasks" width="100%" />
</p>

<details>
<summary><strong>View Mutation Comparison, Task Diversity Jaccard Heatmap &amp; Per-Task Performance Charts</strong></summary>

- **Before vs. After Mutation Coverage**: [`docs/assets/charts/mutation-score-comparison.svg`](./docs/assets/charts/mutation-score-comparison.svg)
- **Pairwise Task Diversity (Max Jaccard `0.156` / Raw `0.157`, `0` Overlapping Hunks)**: [`docs/assets/charts/task-diversity-jaccard.svg`](./docs/assets/charts/task-diversity-jaccard.svg)
- **Latency & Export Validation Timing (`639.95s` Clean Replay)**: [`docs/assets/charts/benchmark-performance.svg`](./docs/assets/charts/benchmark-performance.svg)
- **Raster Heatmap Mirror (PNG)**: [`docs/assets/charts/benchmark-quality-heatmap.png`](./docs/assets/charts/benchmark-quality-heatmap.png)

Full numerical tables: [`docs/evaluation/benchmark-results.md`](./docs/evaluation/benchmark-results.md).

</details>

---

## Empirical Failure Analysis & Campaign Telemetry

Across `16` factory runs in [`outputs/runs/`](./outputs/runs/) (`76` candidate attempts: `7` run-level accepted, `65` rejected, `4` interrupted in `DISCOVERED`), RepoSmith logged **`2,581,774` total `spent_tokens` across `561` LLM API calls (`62` cache hits)**. *(Note: run manifests store aggregated `spent_tokens`; prompt/completion splits are tracked per-iteration in [`improvement_report.json`](./outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json).)*

Instead of silently passing weak generations, RepoSmith rejected **65 flawed candidate attempts** early across `193` persisted error events:

| Failure Mode Caught | Logged Events | Stage Caught |
|---|---:|---|
| Target snippet anchor drift (`target snippet not found` / `non-unique match`) | `91 + 8` | `ARTIFACTS_READY` (prior to test execution) |
| Reference patch failed generated feature test (`ORACLE_FEATURE_FAIL`) | `31` | Local differential validation |
| Trivial test passed on pristine Click baseline (`NOP_UNEXPECTED_PASS`) | `22` | Local differential validation |
| Syntax / `py_compile` / AST parse failure | `14` | `ARTIFACTS_READY` |
| Budget / rate-limit ceiling halt (checkpoint preserved for `--resume`) | `10` | Pipeline & Improvement budget guard |
| Reference patch broke existing Click upstream tests (`ORACLE_REGRESSION_FAIL`) | `6` | Local differential validation |
| Structured Pydantic schema validation mismatch | `4` | Agent contract parser |
| Strict mutation score `< 90%` after bounded 3-iter repair (`69.23%`, `66.67%`, `0%`) | `3` | `TestImprovementPipeline` |
| Pytest collection / Harbor container `HARNESS_ERROR` | `2 + 1` | Collector & `HarborRunner` |

Declared LLM Models: **`gemini/gemini-2.5-flash`** (Tasks 1, 3, 4, 5 & repair loop) and **`gemini/gemini-3.1-flash-lite`** (Task 2, run `run-20261205-192329-4c737c`). See [`docs/evaluation/performance.md`](./docs/evaluation/performance.md) & [`docs/evaluation/failure-analysis.md`](./docs/evaluation/failure-analysis.md).

---

## CLI Demonstration

Verbatim non-destructive output verifying the exported benchmark without Docker or LLM calls (`2.93s`):

```text
$ reposmith check-env
            RepoSmith Phase 0 Environment Check
┌──────────────────┬────────┬──────────────────────────────┐
│ Component        │ Status │ Details                      │
├──────────────────┼────────┼──────────────────────────────┤
│ Python           │ OK     │ 3.13.14                      │
│ Git              │ OK     │ git version 2.55.0           │
│ Docker           │ OK     │ 29.8.1 (linux)               │
│ Harbor           │ OK     │ 0.25.0                       │
│ LLM key (gemini) │ OK     │ configured                   │
└──────────────────┴────────┴──────────────────────────────┘

$ reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json
{
  "run_id": "replay-20261206-105151-3bdcad",
  "expected_base_commit": "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
  "task_count": 5,
  "passed_count": 5,
  "patch_disjointness": {
    "is_disjoint": true,
    "shared_files": ["src/click/shell_completion.py"],
    "overlapping_hunks": []
  },
  "overall_passed": true,
  "duration_sec": 2.926
}
```

Full 10-command documentation: [`docs/guides/cli-reference.md`](./docs/guides/cli-reference.md).

---

## Security & Reproducibility Guarantees

<p align="center">
  <img src="docs/assets/diagrams/deployment-topology.svg" alt="RepoSmith Deployment & Security Boundaries" width="100%" />
</p>

- **Container Safe Mode by Default**: `docker-compose.yml` drops all Linux capabilities (`cap_drop: [ALL]`), sets `no-new-privileges:true`, runs as non-root user `reposmith`, and omits `/var/run/docker.sock`. Live Harbor validation inside Docker containers requires explicit opt-in via `docker-compose.harbor.yml`.
- **Static Guard (`docker_guard.py`)**: Enforces symlink/root confinement, 40-char SHA commit pinning, `NO_NETWORK`, non-root agent execution, CPU/RAM caps, blocked `COPY tests/` or `COPY solution/` directives, and secret redaction.
- **CI Quality Enforcement ([`.github/workflows/ci.yml`](./.github/workflows/ci.yml))**: Checks `.env` exclusion, `harbor --version`, `ruff check`, strict `mypy`, `pytest -m "not docker"`, and Node `22` Vite/TypeScript production builds.

---

## Installation & Quick Start

```bash
git clone https://github.com/rishmore-07/RepoSmith.git
cd RepoSmith
```

### Run CLI & Inspection Locally

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate | Windows: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cp .env.example .env

reposmith check-env
reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json
reposmith mutate outputs/export/tasks/click-exception-structured-payload --workers 4
```

### Launch Web Control Plane (`http://localhost:8050`)

```bash
# Linux / macOS
docker compose build && docker compose up -d

# Windows inside OneDrive-synced directories (uses TAR context to avoid PAX errors)
powershell -ExecutionPolicy Bypass -File .\scripts\docker-build.ps1
docker compose up -d
```

Then open **`http://localhost:8050`** ([Quick Start Guide](./docs/guides/quickstart.md) &bull; [`DEPLOY.md`](./DEPLOY.md)).

---

## Documentation Index

| Category | Document | Focus |
|---|---|---|
| **Root Evidence** | [`VALIDATION_EVIDENCE.md`](./VALIDATION_EVIDENCE.md) | Direct claim-to-file index across manifests, mutation reports & Harbor logs |
| **Track 1 Audit** | [`HACKATHON_COMPLIANCE.md`](./HACKATHON_COMPLIANCE.md) | Official compliance matrix mapped to `problem-statement.pdf` & `technical-report.pdf` |
| **Architecture** | [`docs/architecture/overview.md`](./docs/architecture/overview.md) | Subsystem overview + links to Orchestration, Intelligence, Mutation, Repair, Harbor, Security & Deployment |
| **Evaluation** | [`docs/evaluation/benchmark-results.md`](./docs/evaluation/benchmark-results.md) | 5-task scores, [`mutation-experiment.md`](./docs/evaluation/mutation-experiment.md), [`failure-analysis.md`](./docs/evaluation/failure-analysis.md), [`performance.md`](./docs/evaluation/performance.md), [`reproducibility.md`](./docs/evaluation/reproducibility.md) |
| **User Guides** | [`docs/guides/judge-guide.md`](./docs/guides/judge-guide.md) | [`quickstart.md`](./docs/guides/quickstart.md), [`cli-reference.md`](./docs/guides/cli-reference.md), [`dashboard-guide.md`](./docs/guides/dashboard-guide.md) |
| **History & Ops** | [`DEPLOY.md`](./DEPLOY.md) &bull; [`PROGRESS.md`](./PROGRESS.md) | Docker OneDrive TAR deployment steps and development log |

---

## Honest Limitations & Future Work

1. **Single Validated Language Stack (`pallets/click` Python/pytest)**: While Innodata Track 1 also lists `colinhacks/zod` (JS/vitest) and `open-source-parsers/jsoncpp` (C++/ctest), all five verified benchmark tasks and AST mutation operators currently target Python/`pallets/click`. Multi-language AST mutators for TypeScript and C++ remain future work.
2. **Walkthrough Video & Live UI Screenshots**: Live UI screenshots (`docs/assets/screenshots/`) and the narrated Team Penguins demo video are not yet committed; capture must happen locally where a desktop Chrome session and screen recorder run.
3. **Host vs. Container Harbor Scope**: Default `docker-compose.yml` disables `/var/run/docker.sock` for least privilege, so live Harbor trials run either natively via CLI or through explicit `docker-compose.harbor.yml` opt-in.
4. **Repository Scale**: AST mutation and full-suite Click regression checks execute quickly (`~4–7s` mutation, `~125–234s` Harbor) on Click (`~556` tests); larger multi-million-line monorepos would require module-scoped regression selection.

---

<p align="center">
  <strong>Team Penguins</strong> &mdash; Innodata AI Hackathon Track 1 (Coding Task Factory) &bull; Packaged under <code>pyproject.toml</code> (MIT metadata)
</p>
