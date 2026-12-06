# Centerpiece Experiment: Closed-Loop Mutation Test Repair (`69.57% -> 100.00%`)

This experiment ([`imp-20261205-152408-728c5b`](../../outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json)) demonstrates why binary **NOP `0.0` / Oracle `1.0`** validation is insufficient on its own—and how AST adversarial mutation testing plus bounded LLM repair closes hidden coverage gaps cleanly.

## Baseline Blind Spot (`16/23` Killed = `69.57%`)

Task: **`click-exception-structured-payload`** (adds `to_dict()` across `ClickException`, `UsageError`, `BadParameter`, `FileError`, and `Exit` in `src/click/exceptions.py`).

Before mutation testing, initial feature tests **already passed Harbor NOP (`0.0`) and Oracle (`1.0`)**. However, scoped AST mutation testing (`23` total mutants after normalizing diff scoping and eliminating `2` artificial suspected-equivalent mutants from `ClickException.format_message` duplicates) revealed **`7` surviving mutants (`0` invalid, `0` suspected_equivalent)**—every single one inside **`BadParameter.to_dict()`**:

![23-Mutant Matrix Before vs After](../assets/charts/mutation-matrix.svg)

### Exact 7 Surviving Mutants Before Repair

| Mutant ID | Line | Category | AST Defect Injected | Why Initial Tests Missed It |
|---|---:|---|---|---|
| `mut-012-inco` | L161 | `incorrect_condition` | Negated `self.param_hint is not None` | Tests constructed `BadParameter` without asserting conditional payload population when `param_hint` was passed vs `None` |
| `mut-018-inco` | L161 | `incorrect_condition` | Inverted `is not` -> `is` | Swapping `None` check did not break coarse assertions |
| `mut-019-miss` | L162 | `missing_logic` | Replaced `param_hint` assignment with `pass` | `BadParameter.to_dict()["param_hint"]` value omission went undetected |
| `mut-020-inco` | L167 | `incorrect_condition` | Negated `self.param is not None` | Missing assertions testing both `param=None` and `param=click.Option(...)` |
| `mut-021-inco` | L167 | `incorrect_condition` | Inverted `self.param is not` -> `is` | Inverted `param` branch still passed original minimal tests |
| `mut-022-miss` | L168 | `missing_logic` | Replaced `param` assignment (`self.param.name`) with `pass` | Tests never checked serialized `"param"` name string field |
| `mut-023-inco` | L164 | `incorrect_condition` | Dropped `not` in `isinstance(self.param_hint, str)` handling | Sequence/tuple `param_hint` normalization (`"--count"`) was unexercised |

## Bounded 3-Iteration Repair Trace (`13,241` Tokens Total)

![Repair Convergence Timeline](../assets/charts/repair-timeline.svg)

| Iteration | Duration | Tokens (Prompt + Completion) | Differential Gate Status | Mutation Outcome | Root Observation |
|---|---:|---:|---|---|---|
| **Baseline** | `4.19s` | `0` | Already `NOP 0.0 / Oracle 1.0` | `16/23` (`69.57%`) | `7` survivors in `BadParameter.to_dict` |
| **Iter 1** | `12.03s` | `3,533` (`2,221 + 1,312`) | **REJECTED (`2/4` Oracle fail)** | Blocked before re-mutation | Repair draft expected tuple for `param_hint=("--count", "-c")` while solution normalized sequence hints via `list` / formatted representation |
| **Iter 2** | `13.15s` | `4,813` (`3,541 + 1,272`) | **REJECTED (`3/4` Oracle fail)** | Blocked before re-mutation | Repair draft assumed root `click.Context(dummy)` produced non-empty `command_path` and failed `UsageError(ctx=None)` handling |
| **Iter 3** | `32.52s` | `4,895` (`3,545 + 1,350`) | **ACCEPTED (`4/4` Oracle pass, `0` reg fails)** | **`23/23` (`100.00%`)** | Augmented `test_feature_...py` killed all `7` remaining mutants (`+0` regressions) |
| **Final Harbor Gate** | `207.80s` | `0` | **Harbor NOP `0.0` / Oracle `1.0`** | Confirmed in Docker | Total repair run time: `265.68s`, `13,241` total tokens |

> **Key Lesson**: Without differential verification rejecting Iterations 1 & 2 before mutating or committing to the task package, test improvement would have broken Oracle compatibility! Staged evidence for all iterations is preserved under [`outputs/evidence/click-exception-structured-payload/`](../../outputs/evidence/click-exception-structured-payload/improvement/imp-20261205-152408-728c5b/improvement_report.json).
