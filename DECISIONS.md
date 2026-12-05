# RepoSmith Architecture & Engineering Decisions

## D01 — Project Root & Starter Kit Layout
- **Decision**: Keep `RepoSmith-starter/` Markdown specifications and `docs/reference/` in place while placing the Python package (`reposmith/`), tests (`tests/`), CI (`.github/workflows/ci.yml`), `.gitignore`, `.env.example`, and `pyproject.toml` at the Git repository root (`RepoSmith/`).
- **Rationale**: `.github/workflows/` and `.gitignore` must live at the Git root (`origin = rishmore-07/RepoSmith.git`), while preserving `RepoSmith-starter/` avoids breaking open editor tabs or rewriting starter files unnecessarily.

## D02 — Upstream Repository & Pinned Commit Selection
- **Decision**: Select `pallets/click` at release tag `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, dated `2026-11-05`).
- **Rationale**:
  1. Explicitly permitted by `technical-report.pdf` p.1.
  2. Recent stable release tag (`technical-report.pdf` p.2: "a release tag is ideal").
  3. Zero runtime dependencies (`flit_core>=3.11,<4`, `requires-python = ">=3.11"`), pure Python, fast deterministic pytest execution (~10.4s for 2,350 tests).
  4. Rich CLI domain (commands, groups, options, arguments, parameter types, shell completion, formatting, contexts) ideal for 5 substantively distinct feature tasks.

## D03 — `base_commit` Placement in Harbor `task.toml`
- **Decision**: Record `base_commit` (full 40-char SHA) under `[metadata]` in `task.toml` (`schema_version = "1.4"`).
- **Rationale**: `technical-report.pdf` p.2 requires `base_commit` in `task.toml`, while inspection of `harbor==0.25.0` (`harbor/lint/task.py` `_unknown_fields`) shows top-level unknown keys trigger `unknown-config-field` lint errors. `[metadata]` is typed as `dict[str, Any]` in `TaskConfig` and passes `harbor lint` cleanly.

## D04 — Harbor Verifier Mode, Non-Root Agent, and Pinned Base Images
- **Decision**: Default `build_task_config` to `verifier.environment_mode = "separate"`, `artifacts = ["/app"]`, `agent.user = "reposmith"`, `network_mode = "no-network"`, and SHA-256 pinned `FROM` images in generated `Dockerfile`s.
- **Rationale**: Satisfies all `harbor==0.25.0` `lint_task` rules (`shared-verifier`, `root-agent`, `unpinned-image`, `agent-image-test-leak`, `verifier-runtime-install`) while keeping evaluation network-isolated and tamper-resistant. (Will be verified against real `harbor run -a nop` and `-a oracle` Docker execution in Phase 2/3; `artifacts = ["/app"]` transfer semantics for edited Click workdirs will be benchmarked then.)

## D05 — Official Fractional Reward Formula
- **Decision**: Implement `compute_reward` using exact `technical-report.pdf` p.3 rules: any `pass_to_pass` failure -> `0.0`; all `fail_to_pass` pass -> `1.0`; otherwise `fail_to_pass_passed / fail_to_pass_total`; missing/non-finite reward -> `None` (`null` crash).
- **Rationale**: Overrides the simplified binary `0`/`1` assumption in the starter `REQUIREMENTS.md` draft.

## D06 — Isolated Workspaces & Venvs
- **Decision**: Clone `pallets/click` into `workspaces/click` and test it in `workspaces/.click-venv`, separate from RepoSmith's `.venv`, with both `workspaces/` and `.venv/` gitignored.
- **Rationale**: Prevents Click editable installs or test artifacts from contaminating RepoSmith's environment and keeps RepoSmith's Git working tree clean.
