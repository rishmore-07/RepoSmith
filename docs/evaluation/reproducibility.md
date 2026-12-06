# Reproducibility & Verification Protocol

A technical reviewer or hackathon judge can verify all code quality checks, deterministic tests, exported task packages, mutation proofs, and chart generation **without spending any LLM quota or altering existing outputs**.

## 1. Non-Destructive Structural & Disjointness Replay (`~3s`, Zero Docker, Zero LLM)

Verifies that all five exported task packages exist intact, pin Click commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, have valid `instruction.md`, `solution/`, `tests/`, `environment/`, and `task.toml`, pass `docker_guard`, apply cleanly in isolation, and contain zero overlapping hunks:

```bash
reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json
```

Expected highlights:
- `task_count: 5`, `passed_count: 5`, `overall_passed: true`
- `patch_disjointness.is_disjoint: true`, `overlapping_hunks: []`

## 2. Re-Run Deterministic AST Mutation Proof (`~5–30s`, Zero LLM)

Re-executes scoped AST mutation testing against any packaged task:

```bash
reposmith mutate outputs/export/tasks/click-exception-structured-payload --workers 4 --json
```

Expected: `killed_mutants: 23`, `survived_mutants: 0`, `mutation_score_strict: 1.0`.

## 3. Full Harbor Container Replay (`~10.7m`, Requires Local Docker Daemon)

Re-runs official `harbor==0.25.*` `nop` (`reward=0.0`) and `oracle` (`reward=1.0`, `556/556` Click regressions) on every exported task:

```bash
# Single task check (~2m)
reposmith validate outputs/export/tasks/click-exception-structured-payload --repeats 1

# Full 5-task cross-task replay (~10.7m)
reposmith replay --tasks-dir outputs/export/tasks --harbor --repeats 1
```

## 4. Regenerate Quantitative Charts & Diagrams Deterministically

Regenerates all `15` SVG and PNG visual assets under `docs/assets/` directly from `outputs/export/`, `outputs/evidence/`, and `scripts/generate_readme_assets.py` (no external matplotlib/cairo dependencies):

```bash
python scripts/generate_readme_assets.py
```

## 5. Software Quality, Static Typing, Unit Suite & Frontend Build

Matches `.github/workflows/ci.yml`:

```bash
ruff check reposmith backend scripts tests
mypy reposmith backend scripts tests
pytest -m "not docker"
npm --prefix frontend run build
```

## 6. Fresh Task Generation (Requires `GEMINI_API_KEY`)

To test live end-to-end generation on a pinned repository clone in `workspaces/click`:

```bash
reposmith check-env
reposmith inspect --commit cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
reposmith generate --max-tasks 1 --harbor --improve-tests --target-score 0.9
```
