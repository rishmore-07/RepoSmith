# Repository Intelligence Engine

Large repositories cannot be shoved blindly into LLM context windows without causing hallucinated imports, drifting patch anchors, and duplicate features. RepoSmith's [`reposmith/intelligence/`](../../reposmith/intelligence/analyzer.py) layer builds a deterministic knowledge graph on every pinned `(upstream_url, commit_sha)` before invoking an LLM.

## Pipeline Modules

| Module | Function / Class | Output |
|---|---|---|
| [`ast_mapper.py`](../../reposmith/intelligence/ast_mapper.py) | AST symbol extraction | Module paths, classes, functions, methods, decorators, signatures, and exact `[start_line, end_line]` ranges |
| [`dependency_graph.py`](../../reposmith/intelligence/dependency_graph.py) | Import & module graph | Internal module dependencies and candidate impact neighborhoods |
| [`doc_inventory.py`](../../reposmith/intelligence/doc_inventory.py) | Docs & changelog indexing | Markdown/RST documentation headings and API surface terms |
| [`test_mapper.py`](../../reposmith/intelligence/test_mapper.py) | Pytest structure mapping | Test files, fixture conventions (e.g., Click `CliRunner`), and target module test coverage |
| [`opportunity_engine.py`](../../reposmith/intelligence/opportunity_engine.py) | Deterministic candidate seeding | Ranked extensibility hotspots combining AST density, public classes, and test proximity |
| [`novelty.py`](../../reposmith/intelligence/novelty.py) | `check_feature_novelty()` | Tokenized (`_norm_tokens`) overlap detection against existing codebase symbols and packaged tasks |
| [`retriever.py`](../../reposmith/intelligence/retriever.py) | `retrieve_context()` | Bounded BM25-style snippet slicing (`_slice_lines`) excluding short `@overload` stubs (`_is_overload_stub`) |
| [`cache.py`](../../reposmith/intelligence/cache.py) | SHA cache store | Content-addressed persistence under `outputs/cache/` keyed by repository URL + 40-char `base_commit` |

## Why Deterministic Pre-Indexing Matters

- **Anchor Precision**: When `SolutionEngineer` edits `src/click/exceptions.py`, it sees exact AST line bounds and actual symbol signatures rather than guessing line context. (Even with indexing, anchor drift accounted for `91` retry events across campaign runs until exact uniqueness verification rejected non-matching snippets immediately before expensive test runs.)
- **Overload Filtering**: Libraries like `pallets/click` make heavy use of `@typing.overload` stubs before actual method definitions. `_is_overload_stub()` skips overload declarations during context retrieval so agents receive real method bodies rather than type-stub shells.
- **Repeat Inspection Speed**: Inspecting `pallets/click` at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` builds a reusable cached artifact across subsequent `generate`, `mutate`, and UI `/api/inspect-repo` calls unless `--no-cache` is explicitly passed.
