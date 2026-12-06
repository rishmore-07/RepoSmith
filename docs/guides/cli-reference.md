# CLI Reference

RepoSmith provides a 10-command Typer CLI (`reposmith <command> [OPTIONS]`, or `python -m reposmith.cli ...`). Run `reposmith --help` or `reposmith <command> --help` for interactive help.

## Command Summary

| Command | Purpose | Requires Docker | Requires LLM Key |
|---|---|:---:|:---:|
| `version` | Print installed RepoSmith package version | No | No |
| `check-env` | Verify Python, Git, Docker, Harbor `0.25.0`, and LLM key configuration | Checks status | Checks status |
| `inspect` | Parse pinned repository into AST/dependency/doc/test knowledge graph | No | No |
| `generate` | Run multi-agent state machine to synthesize, validate, and accept tasks | Optional (`--harbor`) | Yes |
| `validate` | Run official Harbor `nop` (`0.0`) and `oracle` (`1.0`) container trials | Yes | No |
| `mutate` | Synthesize & evaluate scoped AST mutants on a packaged task | No | No |
| `improve` | Run bounded closed-loop mutation test repair (max 3 iterations) | Default (`--harbor`) | Yes |
| `replay` | Verify patch independence, base commit pinning, disjointness, and Harbor execution | Default (`--harbor`) | No |
| `report` | Generate `benchmark_quality_report.json` & Markdown summary | No | No |
| `export` | Assemble clean `outputs/export/`, replay via Harbor, and build `.zip` | Default (`--verify-harbor`) | No |

## Detailed Options

### `reposmith inspect`

```bash
reposmith inspect [--workspace PATH] [--commit SHA] [--output PATH] [--query STR] [--max-opportunities 1..30] [--no-cache] [--json]
```

### `reposmith generate`

```bash
reposmith generate \
  [--max-tasks 1..5] \
  [--pool-size 1..12] \
  [--max-retries 1..5] \
  [--budget-tokens >=1000] \
  [--max-calls >=10] \
  [--resume RUN_ID] \
  [--no-cache] \
  [--improve-tests / --no-improve-tests] \
  [--target-score 0.5..1.0] \
  [--harbor / --no-harbor] \
  [--harbor-repeats 1..5] \
  [--workers / -w 1..8] \
  [--avoid-existing / --no-avoid-existing] \
  [--max-waves 1..4] \
  [--json]
```

### `reposmith validate`

```bash
reposmith validate {task_dir} [--repeats / -k 1..5] [--delete / --no-delete] [--keep-containers] [--timeout-sec >=1.0] [--json]
```

### `reposmith mutate`

```bash
reposmith mutate {task_dir} [--workers / -w 1..8] [--max-mutants / -m 1..100] [--timeout-sec >=1.0] [--json]
```

### `reposmith improve`

```bash
reposmith improve {task_dir} \
  [--target-score 0.5..1.0] \
  [--max-iterations 1..3] \
  [--workers / -w 1..8] \
  [--max-mutants / -m 1..100] \
  [--timeout-sec >=1.0] \
  [--budget-tokens >=1000] \
  [--harbor / --no-harbor] \
  [--harbor-repeats 1..5] \
  [--mutation-report PATH] \
  [--json]
```

### `reposmith replay`

```bash
reposmith replay [--tasks-dir PATH] [--harbor / --no-harbor] [--repeats / -k 1..5] [--skip-unchanged / --no-skip-unchanged] [--json]
```

### `reposmith report` & `reposmith export`

```bash
reposmith report [--tasks-dir PATH] [--out-dir PATH] [--json]
reposmith export [--tasks-dir PATH] [--export-dir PATH] [--verify / --no-verify] [--verify-harbor / --no-verify-harbor] [--repeats / -k 1..5] [--archive / --no-archive] [--json]
```
