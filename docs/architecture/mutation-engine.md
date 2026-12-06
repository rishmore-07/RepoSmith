# AST Adversarial Mutation Engine

Passing `Oracle = 1.0` and `NOP = 0.0` proves only that tests fail on an untouched repository and pass on the reference patch—**not** that the tests actually verify the feature's edge cases, branches, or negative paths. Shallow tests (for instance checking `"errors" in payload` without verifying nested `param_hint` conversion) achieve a perfect `1.0` Harbor reward while silently accepting broken agent implementations.

[`reposmith/validation/mutation.py`](../../reposmith/validation/mutation.py) closes this blind spot by injecting synthetic defects directly into the **feature patch's modified AST nodes** and measuring how many subtle regressions the generated test suite kills.

## Five Mutation Operator Categories

Defined in `MutantCategory` ([`reposmith/validation/mutation.py`](../../reposmith/validation/mutation.py)):

1. **`boundary_error`**: Offsets integer numeric literals or comparison bounds (e.g., `<=` -> `<`, `>=` -> `>`, boundary constants `+/- 1`).
2. **`incorrect_condition`**: Flips boolean comparisons, identity checks (`is` <-> `is not`), `in` <-> `not in`, or drops unary `not` operators.
3. **`incorrect_return`**: Alters return values (`return x` -> `return None`, `return True` <-> `return False`, empty collection substitutes).
4. **`missing_logic`**: Replaces non-structural assignment/action statements in newly added solution blocks with `pass` (detecting untested state setup or missing field assignment).
5. **`incomplete_implementation`**: Strips branches or elif/else legs introduced by `solution.patch` to verify partial-implementation resistance.

## Scoped Synthesis & Isolation

```mermaid
flowchart LR
    SP["Accepted solution.patch diff lines"] --> AST["Parse target Python AST"]
    AST --> FILTER["Restrict mutants to changed AST statements only"]
    FILTER --> SYNTH["Synthesize up to max_mutants unique mutant patches"]
    SYNTH --> POOL["Parallel Process/Worktree Pool (-w workers)"]
    POOL --> RUN["Apply solution + mutant, run feature pytest suite"]
    RUN --> CLASSIFY{"Outcome Classification"}
    CLASSIFY -->|"Tests fail"| KILLED["KILLED"]
    CLASSIFY -->|"All feature tests pass"| SURVIVED["SURVIVED (Coverage Gap)"]
    CLASSIFY -->|"Syntax / patch error"| INVALID["INVALID (Excluded)"]
    CLASSIFY -->|"Exceeds timeout_sec"| TIMEOUT["TIMED_OUT"]
```

## Exact Scoring & Classification Rules

From [`reposmith/validation/mutation.py`](../../reposmith/validation/mutation.py):

- **Candidate statuses (`MutantStatus`)**: `killed`, `survived`, `invalid`, `timed_out`, `suspected_equivalent`.
- **Exclusion rule**: Mutants that are `invalid` (failed patch apply or syntax check) or `suspected_equivalent` (provably behavior-preserving transforms) are excluded from effective denominators:
  - `executed = killed + survived`
  - `effective_total = killed + survived + timed_out`
  - `mutation_score_killed_over_executed = round(killed / executed, 4)`
  - `mutation_score_strict = round(killed / effective_total, 4)`
- Across the final 5 exported benchmark tasks, **0 mutants** were excluded as `invalid` or `suspected_equivalent`, so strict and executed scores match identically (`45/45 = 100.00%`).

## Why Pre-Existing vs Post-Repair Normalization Matters

During development of the mutation suite, two edge cases produced misleading noise until fixed cleanly in `mutation.py`:

1. Earlier diff hunks included duplicate code outside `ClickException.format_message` vs scoped newly touched statements; normalizing AST diff scoping restricted mutants accurately to genuinely changed solution behavior.
2. Artificial `suspected_equivalent` mutants were isolated and excluded from denominators so the agent repairs real test blind spots (e.g., `BadParameter.to_dict` missing branch assertions) instead of wasting tokens trying to kill no-op mutations.
