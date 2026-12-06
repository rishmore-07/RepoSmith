# Innodata Hackathon Judge Guide

Choose the depth that matches your review schedule. Every command below runs without spending any LLM API quota unless explicitly noted.

## 2-Minute Verification (No Docker, No API Key)

Confirm environment, inspect the 5 exported tasks, and verify structural independence, spec-leakage hygiene, and disjointness across all patches:

```bash
reposmith check-env
reposmith replay --tasks-dir outputs/export/tasks --no-harbor --json
reposmith report --tasks-dir outputs/export/tasks
```

Also review:
- [`HACKATHON_COMPLIANCE.md`](../../HACKATHON_COMPLIANCE.md) — official Track 1 requirement matrix.
- [`VALIDATION_EVIDENCE.md`](../../VALIDATION_EVIDENCE.md) — trace every metric back to persisted JSON logs.

## 10-Minute Interactive & Mutation Check

1. Launch the web UI container (`docker compose up -d`) and visit **`http://localhost:8050`**.
2. Inspect the **Overview**, **Proof Lab** (walk through Iterations 1, 2, and 3 of `69.57% -> 100.00%`), and **Task Explorer** (`5/5` tasks, specs, diffs, and Harbor logs).
3. Verify AST mutation scores deterministically on CLI (`0` LLM calls):

```bash
reposmith mutate outputs/export/tasks/click-exception-structured-payload --workers 4
```

## 30-Minute Independent Harbor Proof

Run official **Harbor `0.25.0`** `nop` (`0.0`) and `oracle` (`1.0` + `556/556` regressions) Docker verification:

```bash
# Verify Task 1 (~2m)
reposmith validate outputs/export/tasks/click-exception-structured-payload --repeats 1

# Or replay all 5 exported tasks sequentially (~10.7m)
reposmith replay --tasks-dir outputs/export/tasks --harbor --repeats 1
```

## Deep Engineering Audit

1. Inspect agent isolation boundaries in [`reposmith/agents/contracts.py`](../../reposmith/agents/contracts.py) — confirm `TestEngineer` receives `TestAuthorContext` without seeing `solution.patch`.
2. Audit static container & anti-leakage checks in [`reposmith/sandbox/docker_guard.py`](../../reposmith/sandbox/docker_guard.py).
3. Compare staged failed repair diffs (`staged_iter_1`, `staged_iter_2`) vs. accepted `staged_iter_3` under `outputs/evidence/click-exception-structured-payload/`.
4. Inspect live failure logs across 16 factory runs in [Failure Analysis](../evaluation/failure-analysis.md).
