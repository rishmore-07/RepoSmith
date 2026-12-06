# Harbor Validation & Cross-Task Replay

Every candidate task accepted locally must survive independent execution under the official `harbor==0.25.*` (`0.25.0`) benchmark harness inside isolated Linux Docker containers ([`reposmith/validation/harbor_runner.py`](../../reposmith/validation/harbor_runner.py)).

![Harbor NOP and Oracle Verification](../assets/diagrams/harbor-nop-oracle.svg)

## The NOP vs. Oracle Proof Matrix

RepoSmith invokes Harbor (`harbor run -p <task_dir> -a <agent> -k <repeats> -o <out_dir> --no-delete -y`) twice per validated package:

| Trial Agent | Container State | Expected Outcome | Reward | Failure Condition |
|---|---|---|---|---|
| **`nop`** | Clean upstream commit `cf19179e` without any solution patch applied | **All new feature tests MUST FAIL** while existing upstream tests remain passing | `0.0` | Reward `> 0.0` means tests pass without the feature (trivial or mis-targeted assertions) |
| **`oracle`** | Upstream commit patched cleanly with `solution/solve.sh` (`solution.patch`) | **All new feature tests AND all 556 Click regression tests MUST PASS** | `1.0` | Any regression failure overrides reward to `0.0` (`ORACLE_REGRESSION_FAIL`) |

### Reward & Regression Precedence

Implemented across [`reposmith/validation/reward.py`](../../reposmith/validation/reward.py) and test harness scripts (`tests/test.sh`):

- Fractional feature reward equals `feature_passed / feature_total` whenever `regression_failed == 0`.
- If **any** regression test fails (`regression_failed > 0`), reward is forced immediately to **`0.0`**, blocking regressions from masking partial feature wins.
- CTRF JSON outputs (`ctrf_feature.json`, `ctrf_regression.json`) and raw `/verifier/reward.txt` & `/verifier/test-stdout.txt` are archived under `outputs/evidence/<slug>/val-*/`.

## Cross-Task Independence & Replay Verification

Passing isolated single-task Harbor checks is necessary, not sufficient: a benchmark of 5 tasks must also be cleanly distinct and independently applicable onto the shared pinned commit (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).

[`replay_benchmark()`](../../reposmith/pipeline/benchmark.py) verifies:

1. **Pinned Base Commit Match**: Every `task.toml` matches `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.
2. **Independent Clean-Room Patch Apply (`_verify_independent_patch_apply`)**: Each task's `solution.patch` applies cleanly in isolation with `git apply --check`.
3. **AST/Hunk Disjointness**: Across all 5 tasks, even though `schema-introspection-descriptor-to-shellcomplete` and `shell-completion-filtering-middleware` both extend `src/click/shell_completion.py`, `overlapping_hunks == []` (`is_disjoint = true`).
4. **Export Replay Verification**: `reposmith export` validates copied task trees inside `outputs/export/tasks/` using fresh Harbor runs before generating `outputs/reposmith-track1-benchmark.zip`.
