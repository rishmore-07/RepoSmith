# Autonomous Closed-Loop Test Repair

When `MutationReport` reveals surviving mutants (`mutation_score_strict < target_score`, default `0.90`), RepoSmith launches `TestImprovementPipeline` ([`reposmith/pipeline/test_improvement.py`](../../reposmith/pipeline/test_improvement.py)) to strengthen `tests/test_feature_<slug>.py` without altering `solution.patch` or `instruction.md`.

![Bounded Repair Timeline](../assets/charts/repair-timeline.svg)

## Bounded Closed-Loop Algorithm

Each run executes at most `max_iterations` (`1–3`, default `3`) and tracks cumulative tokens under `budget_tokens` (default `80,000`):

```mermaid
sequenceDiagram
    participant M as Mutation Engine
    participant R as TestRepairAgent
    participant D as Differential Pytest Gate
    participant H as Harbor Docker Gate

    M->>R: Baseline MutationReport (killed, survived list + AST hunks)
    loop Iteration 1..max_iterations (while score < target_score)
        R->>D: Propose additional/strengthened pytest tests (TestRepairDraft)
        D->>D: Check NOP fails (reward=0.0) & Oracle passes feature + full regression
        alt Differential check fails
            D-->>R: REJECT iteration patch + failure trace, feedback into next iteration
        else Differential check passes
            D->>M: Re-run AST mutation suite on augmented test file
            M-->>D: Updated score & remaining survivors
        end
    end
    D->>H: Run real Harbor NOP + Oracle container validation on final task package
    H-->>M: Persist TestImprovementReport + staged diffs + reward confirmation
```

## Crucial Quality Invariant: Differential Rejection

A naive repair agent asked to *"kill more mutants"* often writes overly specific tests that make wrong assumptions about untouched edge behavior—causing `Oracle` tests to fail! RepoSmith prevents test-suite corruption via `_verify_tests_differential_isolated()`:

1. **NOP Must Still Fail**: Newly added tests cannot pass against the baseline repo (`nop_reward == 0.0`).
2. **Oracle Must Still Pass Everything**: Both newly added feature assertions **and** upstream regression tests must pass `100%` against `solution.patch`.
3. **Iteration Atomicity**: If an iteration fails differential verification—as happened in **Iteration 1** (`2/4` Oracle fail on `param_hint` tuple vs list) and **Iteration 2** (`3/4` Oracle fail on root Context `command_path == ""`) of the `click-exception-structured-payload` experiment—the failed draft is staged for provenance, rejected cleanly, and its pytest failure trace is passed into the next iteration rather than corrupting the task package.

See the full empirical trace in [Mutation Experiment Proof](../evaluation/mutation-experiment.md).
