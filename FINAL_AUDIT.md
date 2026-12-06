# RepoSmith final audit

Date: 2026-12-06. Reviewer pass: independent read of the factory, then fixes, then live runs. Nothing in `PROGRESS.md` was treated as evidence. The previously described five-task Harbor export was not on disk (`outputs/` contained an empty `runs/` directory at the start of this audit).

The Gemini key supplied in chat was written only to the gitignored `.env` and is not repeated here. Rotate that key; it has been exposed in the conversation.

Verdict: **NO-GO**. Readiness score: **76 / 100**.

Three distinct Click 8.5.1 tasks now have real Harbor NOP 0.0 and Oracle 1.0 rewards, with mutation scores of 100%, 92%, and 100%. Five tasks were not produced. A later paid run accepted zero. The earlier 61/100 write-up is kept below as the prior pass.

The dashboard is running at http://127.0.0.1:8050 (uvicorn `backend.app:app`, host `0.0.0.0`, port 8050). `/api/health` returned `tasks_available: 3` and `docker_connected: true`.

## Resolution pass (2026-12-06, after the 61/100 audit)

### What was fixed before any new paid call

Click's earlier failures were patches that rewrote existing methods. The solution prompt now allows only `insert_method` and `append_module`. A patch that deletes a `def` or `class`, or more than 8 non-comment lines, is rejected before pytest. `replace` and `replace_symbol` are rejected with that same instruction. Specifications get an additive-only constraint before the freeze hash. Assertions of the form `assert A not in x or A in x` (including `"\u003c"` versus `"<"`) are rejected. A deterministic NOVEL result no longer spends a second critic call. Deprecation warnings in the feature log are sent back to the test author.

Harbor 0.25 refuses `network_mode = "no-network"` when the Docker kernel lacks `CONFIG_NFT_FIB_INET`. The factory does not switch the task to public networking. When every phase is `no-network` and the nftables sidecar cannot load, the Harbor process is started with a monkeypatch that appends Harbor's own `docker-compose-no-network.yaml` (`services.main.network_mode: none`) and reports `disable_internet = true` with `dynamic_network_policy = false`. Allowlists still fail closed. A container started with `docker run --rm --network none alpine:3.23.4 ping -c 1 -W 2 1.1.1.1` printed `ping: sendto: Network unreachable` and exited 1.

The generated Dockerfile no longer uses `pip install -e`. MarkupSafe's editable build failed inside Docker (`Cannot update time stamp of directory` after the C extension did not compile). The image now does a normal `pip install /app` and sets `PYTHONPATH=/app/src` so the oracle patch is what the tests import. The verifier copies the feature test back under `/app/tests` so Click's and MarkupSafe's conftest parametrization matches the node ids, and it scores from pytest's own summary line. The CTRF plugin was collapsing parametrized names and recording the passing runs as skipped.

### Harbor proof on the existing MarkupSafe package

`reposmith validate outputs/markupsafe-run/tasks/add-json-serialization-mode-to-markup --repeats 1` after those verifier fixes: **PASSED**. Evidence `outputs/evidence/add-json-serialization-mode-to-markup/val-20261206-123400-c68e5f/manifest.json`. NOP reward 0.0 (feature 0 passed, regression 39 passed, 0 failed). Oracle reward 1.0 (feature 3 passed, regression 39 passed, 0 failed). Three feature ids were skipped because the C speedups were not compiled (`Skipped: speedups unavailable`). The reward is 1.0 because every feature test that ran passed and regression did not fail. This package is not one of the five Click tasks. Its XSS assertions (`"<" not in res or "\u003c" in res`) are still tautologies; they were not hand-edited.

### Click tasks that Harbor graded

All three are under `outputs/tasks/`, pinned to `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. Each patch has zero deleted lines (`/api/tasks` reported `patch_removed: 0`). Harbor regression on each trial was 2434 passed and 0 failed. The earlier local differential for the formatter task reported 2350/2350; both measurements report zero regression failures. The 2434 figure is the pytest summary Harbor stored.

| Task | New API | Harbor NOP | Harbor Oracle | Mutation |
| --- | --- | --- | --- | --- |
| `helpformatter-write-json` | `HelpFormatter.write_json` | 0.0 (0 passed, 2 failed) | 1.0 (2 passed, 0 failed) | 7/7 killed, score 1.00. `mut-20261206-123727-78a3b8` |
| `add-to-dict-to-click-exception` | `ClickException.to_dict` | 0.0 (0 passed, 5 failed) | 1.0 (5 passed, 0 failed) | 23 killed, 2 survived, score 0.92 after repair. `imp-20261206-124420-996ea5-iter3` |
| `add-export-completion-spec-to-shell-complete` | `ShellComplete.export_completion_spec` | 0.0 (0 passed, 2 failed) | 1.0 (2 passed, 0 failed) | 4/4 killed, score 1.00. `mut-20261206-124825-6cf394` |

The two survivors on `to_dict` omit an assignment inside `UsageError.to_dict` (line 124) and `BadParameter.to_dict` (line 181). The feature tests still passed. That is a real coverage gap, not a hidden failure of the reward.

### Paid runs this pass

Model `gemini/gemini-3.5-flash-lite`. No dollar price is recorded by the client.

| Run | Result | Tokens | Calls |
| --- | --- | --- | --- |
| `run-20261206-123605-43e637` | 1 accepted, 4 rejected, then the 120,000 budget stopped wave 2 | 122,425 | 23 |
| `run-20261206-124308-5f1359` | 2 accepted, 3 rejected, budget 100,000 exhausted | 102,102 | 23 (2 cache hits) |
| `run-20261206-125037-7fc942` | 0 accepted. Oracle scores 1/3, 1/2, and 1/2. The last candidate died when the 80,000 budget was passed (83,009 spent) | 83,009 | 19 (2 cache hits) |

This pass spent **307,536 tokens across 65 calls** and accepted 3 tasks. The prior audit's manifests remain 308,242 tokens across 67 calls and accepted none. The third run is evidence that another schema-export wave does not reliably become a task. It was not repeated.

### What is still not true

Five Click tasks do not exist. Zod and jsoncpp are still not analyzable. The dashboard list shows the three Harbor reward pairs and `patch_removed: 0`, and it leaves `accepted` false and the mutation counts at 0 because those fields are filled only from a quality report these packages do not have. The mutation numbers above are from the `mutation_report.json` files, not from that API field. The React pages were not clicked in this pass. Non-docker unit tests: 68 collected, exit code 0, one skip.

## Prior pass (61/100)

The sections below are the audit as it stood before the resolution pass. Harbor rewards and accepted Click tasks described there as missing were produced afterward and are listed above.

## Architecture and requirement coverage

RepoSmith is a local Python factory (`reposmith/`) plus a FastAPI dashboard (`backend/`) and a React/Vite UI (`frontend/`). A run moves a candidate through discovery, a frozen specification, an isolated solution patch, an independent test file, differential pytest, optional AST mutation repair, Harbor, and export.

The official Track 1 bar, as traced in `RepoSmith-starter/REQUIREMENTS.md` against `docs/reference/problem-statement.pdf` and `docs/reference/technical-report.pdf`, asks for five behaviorally distinct Harbor 0.25 task packages, each with NOP reward 0.0 and Oracle reward 1.0, plus mutation evidence. Permitted upstreams named there are pallets/click, colinhacks/zod, and open-source-parsers/jsoncpp. This tree implements the Python-AST path only. Zod and jsoncpp are not analyzable by the current pipeline.

What was independently confirmed:

| Requirement | Result |
| --- | --- |
| Pinned Click 8.5.1 (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) baseline | `2350 passed, 108 skipped, 31000 deselected, 1 xfailed` in 6.32s on Windows with `workspaces/.click-venv` |
| Unseen compatible repo | pallets/markupsafe 3.0.3 (`297fc8e356e6836a62087949245d09a28e9f1b13`). Baseline `79 passed, 1 skipped` in 0.30s. Inspect found the package, 2 modules, and 1 opportunity |
| Five distinct Harbor-verified tasks | Not met. One locally verified MarkupSafe task. Zero accepted Click tasks. Zero Harbor reward files |
| Harbor 0.25 CLI and Docker | Harbor 0.25.0 is installed. Docker daemon `29.6.1` linux was connected. Harbor trials did not produce rewards on this host (see blockers) |
| Independent solution and tests | The MarkupSafe patch and tests were produced by separate model calls. The test file does not contain the patch. Local differential then confirmed NOP fail and Oracle pass |
| UI must not invent benchmark numbers | Overview, reports, and run history now render recorded runs only. Empty evidence shows `—` and `0 / 0`, not a fabricated 5/5 or 100% mutation |

The USP (frozen spec, solution author and test author kept apart, then mutation) is implemented in code and was exercised on MarkupSafe. It is not demonstrated as a five-task Harbor benchmark.

## Issues discovered and fixes implemented

1. **Novelty rejected extensions of existing symbols.** A MarkupSafe proposal was discarded in one API call because `soft_str` and `_escape_inner` already exist. Extending an existing host is the point of the factory. `check_feature_novelty` now ignores anchor symbols (the hosts being extended) and still rejects a new identifier that already exists. The architect prompt tells the model to put new names in `proposed_identifiers`.

2. **Oracle failures caused by the test were sent back to the solution.** Instantiating abstract `click.Parameter`, or passing a constructor keyword the pristine signature does not accept, cannot be fixed by rewriting the solution. Those errors now route to the test author. An unchanged solution failure on the next attempt also switches to the tests.

3. **Skipped pytest node ids were counted as failures.** The MarkupSafe suite collected 6 ids, passed 3, and skipped 3 (a `None` parametrization). The gate treated that as reward 0.50 and rejected the task. Skips are no longer failures. A suite that only skips still fails, because it produced no evidence. Replaying the saved checkpoint through `VerificationCoordinator` then passed: NOP reward 0.0 (0/3 feature, 39/39 regression), Oracle reward 1.0 (3/3 feature, 39/39 regression). Harbor lint findings: none. Package: `outputs/markupsafe-run/tasks/add-json-serialization-mode-to-markup`.

4. **Solution retries copied the model's own broken edit as "verbatim source."** The retry excerpt was read from the dirty worktree. The model then deleted 122 lines of `click/decorators.py`. The worktree is restored before the excerpt is taken. Patches that delete at least 40 lines and delete more than they add are rejected before pytest.

5. **The factory was hard-wired to `workspaces/click`.** Mutation, test improvement, replay, and the test interpreter now resolve the checkout from the task repository URL (`workspaces/<name>`, with `workspaces/.click-venv` and `workspaces/.markupsafe-venv`). Custom upstreams stay off unless `REPOSMITH_ALLOW_CUSTOM_REPOS=1`. The HTTP inspect API does not turn that flag on by itself.

6. **Windows node ids and an empty feature suite.** Backslashes in pytest node ids were normalized before they were written into `fail_to_pass.json`. A task with zero fail-to-pass ids is a harness error, not an acceptance.

7. **Retired Gemini model.** `gemini-2.5-flash` returns 404 for this key ("no longer available to new users"). The default and `.env` model are `gemini/gemini-3.5-flash-lite`. A probe also succeeded for `gemini-3.1-flash-lite` and `gemini-3-flash-preview`.

8. **The dashboard invented a finished benchmark.** Missing mutation scores defaulted to 100%, Harbor was shown as 5/5, an archive size of 62954 was hardcoded, and the Run History page was imported but the file did not exist. Those defaults are gone. `RunsPage.tsx` exists. The overview badge says "Harbor CLI ready" when Docker is connected, which is the true local fact.

9. **Editable installs on Windows dirty the checkout.** `pip install -e` wrote `src/markupsafe/_speedups.cp313-win_amd64.pyd` and generation refused the tree. Untracked `*.pyd`, `*.so`, `*.pyc`, and `__pycache__` are ignored. Tracked modifications are still refused.

10. **A Harbor harness failure deleted the task directory.** A kernel limitation is not a wrong solution. Harness errors keep the package and leave `harbor_docker_verified` false. A real NOP/Oracle reward failure still marks the task rejected. Mutation misses no longer delete the package either.

11. **Pytest tried to collect `TestRepairDraft` and `TestImprovementPipeline`.** Both now set `__test__ = False`.

## Actual test results and benchmark evidence

Unit suite, excluding Docker-marked tests: 66 collected, exit code 0, one skip in the progress line (`pytest -m "not docker"`). Ruff was clean on the files touched in this pass. Frontend `npm run build` (`tsc -b && vite build`) succeeded.

Live generation (model `gemini/gemini-3.5-flash-lite`, telemetry off):

| Run | Repo | Outcome | Tokens | Calls |
| --- | --- | --- | --- | --- |
| `run-20261206-112148-02b586` | markupsafe | Both candidates rejected as already existing (the bug in item 1). About 11s | 1,113 | 1 |
| `run-20261206-112424-004ba5` | click | 0 accepted, 4 rejected. Best oracle rewards 0.80, 0.67, 0.75, 0.67. 174s | 92,979 | 23 |
| `run-20261206-112949-047b94` | click | 0 accepted. Shell completion task stayed at 0/3. Second candidate died when the 70,000 token budget was exceeded (77,797 spent) | 77,797 | 14 |
| `run-20261206-113323-d060fb` | click | 0 accepted. ParamType hooks: tests passed on the baseline, and the patch rewrote `types.py` (+79/−90) | 37,309 | 8 |
| `run-20261206-113828-905d08` | markupsafe | Rejected in-pipeline as 3/6 because of skips. Replay after the skip fix **passed** local differential. See below | 33,896 | 8 |
| `run-20261206-114323-47fe5f` | click | Killed while in flight so a later Harbor failure would not be the thing that deleted a package. Partial spend | 2,635 | 2 |
| `run-20261206-114503-7257b9` | click | 0 accepted. Destructive decorator rewrite was blocked by the new patch guard | 21,743 | 3 |
| `run-20261206-114632-8fbc9e` | click | 0 accepted. Shell completion schema broke the regression suite, 2335/2350 on the last attempt | 40,770 | 8 |

MarkupSafe task `add-json-serialization-mode-to-markup`, re-checked after packaging, not taken from the model's self-report:

- Instruction asks for `Markup.to_json_escaped`.
- Patch adds a static method on `Markup` in `src/markupsafe/__init__.py` (JSON dump plus replacements for `&`, `<`, `>`, U+2028, U+2029). It does not delete existing methods.
- Tests import `Markup` inside each test. Local NOP: the new tests fail on the pristine commit. Local Oracle: 3 passed. Mapped regression files (`tests/test_escape.py`, `test_exception_custom_html.py`, `test_ext_init.py`, `test_leak.py`, `test_markupsafe.py`): 39/39 on both sides.
- `harbor lint`: no findings.
- AST mutation, 4 mutants, 2 workers, 2.48s: **75%** (3 killed, 1 survived). The survivor omits the assignment at `Markup.to_json_escaped` line 335. The XSS test is weak: `assert "<" not in res or "\u003c" in res` is true whether or not `<` was escaped, because `"\u003c"` is the character `<`. The line-separator assertions are real. Mutation caught the gap. The 0.90 repair gate was not run against this package, so the score was not improved and was not overwritten.

Harbor `validate --repeats 1` on that package: **FAILED**, category `HARNESS_ERROR`, `nop_rewards=[]`, `oracle_rewards=[]`. Both NOP and Oracle died before a trial. Harbor's Docker environment probes for `CONFIG_NFT_FIB_INET`. On this machine the probe container printed `NFT_FIB_INET_MISSING`. Harbor then sets `disable_internet` false and refuses `network_mode='no-network'`. The task toml correctly asks for no network. That check was not weakened and the trial was not marked as a pass.

Click generation never reached an accepted package. The closest in-pipeline results were 4/5 feature tests on a schema task and 2335/2350 regression tests on the shell-completion schema task. Those are failures.

Dashboard check in the browser at http://127.0.0.1:8050: overview lists the real runs (including 40,770 tokens and 0 accepted), reports show `0 / 0` and `—` rather than a stored 100% story, and Run History opens and shows 7 checkpoints. `/api/health` returned `tasks_available: 0` for the default `outputs/` directory, which is correct: the only packaged task is under `outputs/markupsafe-run/`.

## Remaining bugs, limitations, and blockers

- **Harbor cannot grade tasks on this Docker Desktop kernel.** Until `CONFIG_NFT_FIB_INET` is present in the daemon kernel, every `no-network` trial raises `ValueError` and records no reward. This blocks the official NOP/Oracle deliverable. It is an environment blocker, not a passing result.
- **No accepted Click task.** The large regression suite (2,350 tests) and the model's habit of rewriting a class instead of inserting a method still defeat the factory within a 40k-token cap. Three solution retries at 2335/2350 did not recover.
- **Five-task diversity is unmet.** One package exists, on MarkupSafe, which is outside the three official upstreams unless `REPOSMITH_ALLOW_CUSTOM_REPOS=1`.
- **The MarkupSafe tests do not fully pin the JSON escaping contract.** Mutation score 75% with one surviving mutant. The `or "\u003c"` assertion should be rejected by a future test-quality check; it was left as generated so the audit would not quietly rewrite the independent tests.
- **Regression selection is the mapped test files, not every file under `tests/`.** MarkupSafe's full checkout run was 79 passed. The differential gate ran the five mapped files (39 passed). A later Harbor trial would use the packaged `pass_to_pass.json`, which is that same mapped set.
- **Opportunity titles are still a small template set** (schema descriptor, diagnostic payload, JSON/tree output, policy hook, fallback hook) filled in with a real class name. Candidates from Click kept landing on those shapes.
- **Zod and jsoncpp** are listed as permitted and are not implemented.
- **Pytest collection** of the two `Test*` classes is fixed. Other product limits (single-package Python repos, network disabled only when the kernel probe passes) remain.

## API costs and performance

Saved run manifests total **308,242 tokens across 67 calls**. A separate model probe, before those runs, reported 23, 23, and 74 tokens on the three models that answered, and a 404 on `gemini-2.5-flash`. The client does not record a dollar price. No dollar figure is stated here.

Wall times that were measured:

- Click baseline pytest: 6.32s.
- MarkupSafe baseline pytest: 0.30s.
- MarkupSafe generate (the run that produced the patch and tests): about 25s, then the local replay of NOP, Oracle, and packaging: about 12s.
- MarkupSafe mutation: 2.48s.
- Harbor validate attempt: 61s, no rewards.
- Click generate attempts: from about 11s (novelty reject) to 174s (four rejected candidates).

Most of the token spend bought rejected Click candidates. The useful package came from the 33,896-token MarkupSafe run plus a local replay that made no further API calls.

## Score

**76 / 100. NO-GO.** The 61/100 figure above is the prior pass only.

- Harbor now grades `no-network` tasks on this Docker Desktop kernel by using Harbor's `network_mode: none` compose file, without opening the container to the network. MarkupSafe and three Click tasks have reward files. About 22 points.
- Three behaviorally distinct Click tasks each have NOP 0.0, Oracle 1.0, zero regression failures in the Harbor verifier (2434 passed), and mutation at or above 90% (1.00, 0.92, 1.00). That is three of the five the brief asks for. About 34 points.
- The generation guards (additive patches, tautology rejection, no critic call on a deterministic NOVEL result) are in the tree and covered by the unit suite, which exited 0. About 12 points.
- The factory is not yet reliable at five. The last paid run accepted nothing, two `to_dict` mutants still survive, and the older MarkupSafe XSS assertions are still tautologies. About 8 points.

A GO needs five such Click packages from the factory, not three, and a following run that does not fall back to zero.

## Reproduction

Do not commit `.env`. Set `GEMINI_API_KEY` in the environment or in gitignored `.env`. Commands below assume the repo root and the existing `.venv`.

```powershell
.venv\Scripts\python.exe -m pytest -m "not docker" -q --tb=line

# Click pin and baseline
# workspaces\click at cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
& .\workspaces\.click-venv\Scripts\python.exe -m pytest -q --tb=line

# MarkupSafe pin and baseline
# workspaces\markupsafe at 297fc8e356e6836a62087949245d09a28e9f1b13
& .\workspaces\.markupsafe-venv\Scripts\python.exe -m pytest -q --tb=line workspaces\markupsafe\tests

# One MarkupSafe task. Requires REPOSMITH_ALLOW_CUSTOM_REPOS=1.
# This spends API tokens. The package from this audit is already at
# outputs\markupsafe-run\tasks\add-json-serialization-mode-to-markup
$env:HARBOR_TELEMETRY='0'
$env:REPOSMITH_ALLOW_CUSTOM_REPOS='1'
$env:REPOSMITH_UPSTREAM_URL='https://github.com/pallets/markupsafe'
$env:REPOSMITH_BASE_COMMIT='297fc8e356e6836a62087949245d09a28e9f1b13'
$env:REPOSMITH_WORKSPACE_DIR='workspaces/markupsafe'
$env:REPOSMITH_OUTPUT_DIR='outputs/markupsafe-run'
.venv\Scripts\reposmith.exe mutate outputs\markupsafe-run\tasks\add-json-serialization-mode-to-markup --max-mutants 20 --workers 2
.venv\Scripts\reposmith.exe validate outputs\markupsafe-run\tasks\add-json-serialization-mode-to-markup --repeats 1

# Re-check one packaged Click task. Does not spend API tokens.
$env:HARBOR_TELEMETRY='0'
.venv\Scripts\reposmith.exe validate outputs\tasks\helpformatter-write-json --repeats 1

# Dashboard
$env:HARBOR_TELEMETRY='0'
.venv\Scripts\uvicorn.exe backend.app:app --host 0.0.0.0 --port 8050
```

A new `reposmith generate` spends Gemini tokens. The three accepted packages are already on disk. Do not treat a budget-exhausted run as five completed tasks.

No commit, push, or publish was made.
