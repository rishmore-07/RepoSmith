# Empirical Failure Analysis (16 Factory Runs)

Across 16 recorded factory runs (`outputs/runs/*/manifest.json` and `76` candidate task checkpoints under `outputs/runs/*/tasks/*.json`), **`65` candidate attempts were rejected**, **`7` run-level tasks passed acceptance gates**, and **`4` remained in `DISCOVERED` after run interruption/cancellation**.

Rather than hiding failed generations, RepoSmith's verification pipeline is built specifically to **reject flawed candidates cheaply and early**.

## Empirical Breakdown of Persisted Failures

Auditing all `error_history` entries and non-passing `stage_records` across all `76` candidate checkpoints surfaces **193 logged error events**:

| Category | Logged Events | Stage Caught | Root Cause & Mitigation |
|---|---:|---|---|
| **Anchor Drift / Target Snippet Not Found** | `91` | `ARTIFACTS_READY` (`solution_engineer`) | LLM drafted an edit anchor slightly off from `cf19179e` file text (e.g., `class Parameter:` signature or formatting whitespace). Fixed via deterministic AST retrieval + unique anchor rejection before running tests. |
| **Oracle Feature Failure (`ORACLE_FEATURE_FAIL`)** | `31` | `VALIDATING` (`verification_coordinator`) | Reference patch failed `>= 1` feature test (`0/3`, `2/4`, `3/4` etc.), triggered by solution logic gaps or over-strict test assumptions. Caught locally before Docker container builds. |
| **Baseline Already Passes (`NOP_UNEXPECTED_PASS`)** | `22` | `VALIDATING` (`verification_coordinator`) | At least one generated feature test already passed on unmodified Click (`nop` leakage/triviality). Rejected immediately before Harbor spend. |
| **Syntax / `py_compile` / AST Errors** | `14` | `ARTIFACTS_READY` (`solution_engineer`) | `13` `py_compile` errors + `1` AST validation failure caught immediately after patching. |
| **LLM Quota / Budget Exhaustion** | `10` | Pipeline & Improvement | Token ceiling (`--budget-tokens`), call limit (`--max-calls`), or provider rate limits triggered clean budget halts and checkpoint preservation (`--resume`). |
| **Ambiguous Non-Unique Edit Anchor** | `8` | `ARTIFACTS_READY` (`solution_engineer`) | Snippet matched `> 1` occurrence in large modules like `src/click/core.py`; forced retry with fuller surrounding context. |
| **Upstream Regression Broken (`ORACLE_REGRESSION_FAIL`)** | `6` | `VALIDATING` | Reference patch broke `>= 1` existing Click test out of `556`; immediately rejected (`reward = 0.0`). |
| **Structured JSON Schema Failure** | `4` | `ARTIFACTS_READY` | Agent response failed Pydantic contract validation after retries. |
| **Mutation Score `< 90%` Gate** | `3` | `TestImprovementPipeline` | Candidates scored `69.23%`, `66.67%`, and `0.00%` after bounded 3-iteration repair and were excluded from benchmark export. |
| **Pytest Collection / Import Errors** | `2` | `VALIDATING` | Syntax/import defects inside candidate feature test file caught on dry collection. |
| **Harbor Container Harness Error (`HARNESS_ERROR`)** | `1` | `HarborRunner` | Subprocess/container failure classified explicitly as `HARNESS_ERROR` instead of misreporting pass/fail. |
| **AST Syntax Validation Error** | `1` | `ARTIFACTS_READY` | Caught alongside `py_compile` checks above (`14` total syntax checks across stages). |

## Representative Real Rejected Candidates

1. **`helpformatter-structured-output`** -> Caught by `NOP_UNEXPECTED_PASS` (`1/4` feature tests already passed on pristine Click baseline).
2. **`add-schema-introspection-descriptor`** -> Rejected on `Ambiguous non-unique edit anchor` (`matched 2 times in src/click/core.py`) and partial Oracle (`2/4`, `reward = 0.50`).
3. **`section-level-formatting-templates`** -> Rejected on `ORACLE_FEATURE_FAIL` (`0/3` passing, `reward = 0.00`).
4. **`shell-complete-constraints`** -> Caught immediately at `ARTIFACTS_READY` by `py_compile` on `src/click/shell_completion.py`.

Rejection artifacts stay inspectable in `outputs/runs/` so judges and engineers can trace why low-quality candidates never reached `outputs/export/`.
