# Acceptance and proof-carrying benchmarks

All mandatory official gates must pass; these additional proposed gates strengthen evidence without overriding rules.

1. **Provenance:** approved upstream, full commit, clean checkout, license and dependency/environment metadata; hash artifacts.
2. **Baseline:** existing required regression tests pass; new tests run successfully as a harness but fail because intended feature is absent. Infrastructure failures do not count as feature failures.
3. **Oracle:** reference patch applies cleanly to same base; new and required regression tests pass. Verifier and reward files cannot be changed by candidate.
4. **Harbor:** use actual approved version, exact schema, actual NOP and Oracle runs; expect 0 and 1 respectively if confirmed by rules. Repeat per official policy (proposed three runs per task). Preserve raw logs. No mock reward or parsing guess.
5. **Adversarial testing:** test meaningful wrong variants in isolation, e.g. boundary omission, ignored option, inverted predicate or incomplete behavior. Classify killed, survived, invalid, equivalent (only with justification), unresolved. Report denominator and counts. Reject unresolved meaningful survivors or improve tests independently, then rerun all affected gates. Do not claim complete correctness from mutation score.
6. **Integrity:** solution and test authors have separate context and workspace access; candidate-facing package excludes hidden tests and answer keys according to official harness rules. Check for hardcoded test-specific behavior and forbidden changes.
7. **Diversity:** compare specs, behavior, affected components and overlap; manually review borderline candidates. Five different tasks, not cosmetic variations. Each independently based on pristine upstream.

## Evidence layout (outside official package unless allowed)
`outputs/evidence/<task-id>/<run-id>/`: manifest.json, test logs, Harbor logs, mutation outcomes, environment metadata, artifact hashes. Redact secrets. Record missing results as UNKNOWN, not success.

## Test layers
Unit tests for schemas, parser, state transitions, timeout, cache, paths and reward parsing. Integration tests with disposable repositories and real Docker. One real end-to-end upstream task before five. Final clean-clone replay and fresh generation where budget permits. UI tests only after backend works.

## Release acceptance
Exactly five valid packages; all official requirements confirmed and mapped to evidence; required replay succeeds; no unresolved critical security or integrity issues. Document all limitations, cost and runtime measurements; no invented metrics.
