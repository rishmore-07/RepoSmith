"""Adversarial AST mutation testing to measure behavioral test effectiveness."""

from __future__ import annotations

import ast
import difflib
import hashlib
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from harbor.models.task.config import TaskConfig
from pydantic import BaseModel, Field

from reposmith.agents.worktree_ops import parse_pytest_counts, resolve_repo_test_python
from reposmith.sandbox.git_workspace import resolve_workspace_repo, scoped_safe_directory_args
from reposmith.sandbox.subprocess_utils import run_hidden, subprocess_creationflags
from reposmith.schemas import ensure_within_root

_DIFF_HEADER_RE = re.compile(r"^\+\+\+\s+b/(.+)$")
_HUNK_HEADER_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+(\d+)(?:,(\d+))?\s+@@")
_DEF_WITH_BODY_RE = re.compile(r"^(\s*(?:async\s+)?def\s+[^\n:]+(?:\s*->\s*[^\n:]+)?:\s*\n)", re.M)


class MutantCategory(StrEnum):
    """Mutation operator classes required for adversarial test verification."""

    BOUNDARY_ERROR = "boundary_error"
    INCORRECT_CONDITION = "incorrect_condition"
    INCORRECT_RETURN = "incorrect_return"
    MISSING_LOGIC = "missing_logic"
    INCOMPLETE_IMPLEMENTATION = "incomplete_implementation"


class MutantStatus(StrEnum):
    """Execution outcome classification for a single generated mutant."""

    KILLED = "killed"
    SURVIVED = "survived"
    INVALID = "invalid"
    TIMED_OUT = "timed_out"
    SUSPECTED_EQUIVALENT = "suspected_equivalent"


class GeneratedMutant(BaseModel):
    """In-memory candidate mutant generated deterministically from patched AST."""

    mutant_id: str
    file_path: str
    symbol_name: str
    line_number: int
    category: MutantCategory
    description: str
    mutated_source: str
    patch_text: str
    suspected_equivalent_reason: str | None = None


class MutantRecord(BaseModel):
    """Recorded execution evidence for one evaluated mutant."""

    mutant_id: str
    file_path: str
    symbol_name: str
    line_number: int
    category: MutantCategory
    description: str
    status: MutantStatus
    patch_path: str
    duration_sec: float = 0.0
    exit_code: int | None = None
    reason: str = ""
    test_output_excerpt: str = ""


class TestWeakness(BaseModel):
    """Diagnostic insight derived from a surviving behavioral mutant."""

    mutant_id: str
    category: MutantCategory
    file_path: str
    symbol_name: str
    line_number: int
    description: str
    recommendation: str


class MutationReport(BaseModel):
    """Honest mutation testing summary and persisted evidence links for one task."""

    run_id: str
    task_slug: str
    task_dir: str
    base_commit: str
    oracle_baseline_passed: bool
    total_mutants: int = 0
    killed: int = 0
    survived: int = 0
    invalid: int = 0
    timed_out: int = 0
    suspected_equivalent: int = 0
    effective_total: int = 0
    mutation_score_killed_over_executed: float = 0.0
    mutation_score_strict: float = 0.0
    workers: int = 1
    timeout_sec: float = 30.0
    duration_sec: float = 0.0
    mutants: list[MutantRecord] = Field(default_factory=list)
    weaknesses: list[TestWeakness] = Field(default_factory=list)
    evidence_dir: str = ""
    report_path: str = ""
    summary: str = ""
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def parse_added_lines_from_patch(patch_text: str) -> dict[str, set[int]]:
    """Extract post-patch 1-based line numbers added/modified per file from unified diff."""
    added_by_file: dict[str, set[int]] = {}
    current_file: str | None = None
    new_lineno = 0
    in_hunk = False

    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            in_hunk = False
            current_file = None
            continue
        m_file = _DIFF_HEADER_RE.match(line)
        if m_file:
            rel = m_file.group(1).strip()
            current_file = None if rel == "/dev/null" else rel
            if current_file is not None:
                added_by_file.setdefault(current_file, set())
            in_hunk = False
            continue
        m_hunk = _HUNK_HEADER_RE.match(line)
        if m_hunk and current_file is not None:
            new_lineno = int(m_hunk.group(1))
            in_hunk = True
            continue
        if not in_hunk or current_file is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            added_by_file[current_file].add(new_lineno)
            new_lineno += 1
        elif (
            (line.startswith("-") and not line.startswith("---"))
            or line.startswith("\\ No newline")
        ):
            continue
        else:
            new_lineno += 1

    return {path: lines for path, lines in added_by_file.items() if lines}


def _node_touches_lines(node: ast.AST, target_lines: set[int]) -> bool:
    start = getattr(node, "lineno", None)
    if start is None:
        return False
    end = getattr(node, "end_lineno", start) or start
    return any(ln in target_lines for ln in range(start, end + 1))


def _replace_span_utf8(
    source: str,
    lineno: int,
    col_offset: int,
    end_lineno: int,
    end_col_offset: int,
    replacement: str,
) -> str:
    """Replace an exact Python AST byte-offset span while preserving surrounding code."""
    lines = source.splitlines(keepends=True)
    start_line_bytes = lines[lineno - 1].encode("utf-8")
    end_line_bytes = lines[end_lineno - 1].encode("utf-8")
    prefix = start_line_bytes[:col_offset].decode("utf-8")
    suffix = end_line_bytes[end_col_offset:].decode("utf-8")
    replaced_block = f"{prefix}{replacement}{suffix}"
    new_lines = lines[: lineno - 1] + [replaced_block] + lines[end_lineno:]
    return "".join(new_lines)


def _node_source(source: str, node: ast.AST) -> str | None:
    return ast.get_source_segment(source, node)


def _find_shadowed_functions(tree: ast.Module) -> set[int]:
    """Identify FunctionDef AST node ids immediately overwritten by a later sibling definition."""
    shadowed: set[int] = set()

    def _scan_body(body: list[ast.stmt]) -> None:
        seen_by_name: dict[str, list[ast.AST]] = {}
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Only treat plain functions (no property/setter overload chains) as shadowed
                if not stmt.decorator_list:
                    prev = seen_by_name.get(stmt.name, [])
                    for p in prev:
                        shadowed.add(id(p))
                    seen_by_name.setdefault(stmt.name, []).append(stmt)
            elif isinstance(stmt, ast.ClassDef):
                _scan_body(stmt.body)

    _scan_body(tree.body)
    return shadowed


def _parent_symbol_map(tree: ast.Module) -> dict[int, str]:
    """Map AST node object IDs to enclosing Class.method / function names."""
    mapping: dict[int, str] = {}

    def _visit(node: ast.AST, scope: str) -> None:
        mapping[id(node)] = scope or "<module>"
        next_scope = scope
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            next_scope = f"{scope}.{node.name}" if scope else node.name
        for child in ast.iter_child_nodes(node):
            _visit(child, next_scope)

    _visit(tree, "")
    return mapping


def _make_unified_diff(file_path: str, original: str, mutated: str) -> str:
    diff_lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        mutated.splitlines(keepends=True),
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
    )
    return "".join(diff_lines)


def _is_docstring_stmt(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _generate_mutants_for_file(
    file_path: str,
    source: str,
    target_lines: set[int],
) -> list[GeneratedMutant]:
    """Deterministically generate AST-based mutants scoped to solution-touched lines."""
    tree = ast.parse(source)
    shadowed_ids = _find_shadowed_functions(tree)
    symbol_map = _parent_symbol_map(tree)
    enclosing_func_id: dict[int, int] = {}

    def _index_funcs(node: ast.AST, current_fn_id: int) -> None:
        is_fn = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        next_id = id(node) if is_fn else current_fn_id
        enclosing_func_id[id(node)] = next_id
        for child in ast.iter_child_nodes(node):
            _index_funcs(child, next_id)

    _index_funcs(tree, -1)

    proposals: list[tuple[MutantCategory, ast.AST, str, str]] = []
    # Walk in deterministic AST order
    for node in ast.walk(tree):
        if not _node_touches_lines(node, target_lines):
            continue
        if not all(
            hasattr(node, attr) for attr in ("lineno", "col_offset", "end_lineno", "end_col_offset")
        ):
            continue

        # 1. BOUNDARY_ERROR: integer constants and relational boundaries
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)
        ):
            val = node.value
            alt = 1 if val == 0 else val + 1
            proposals.append(
                (
                    MutantCategory.BOUNDARY_ERROR,
                    node,
                    str(alt),
                    f"Shift integer literal boundary {val} -> {alt}",
                )
            )
            if val > 0:
                proposals.append(
                    (
                        MutantCategory.BOUNDARY_ERROR,
                        node,
                        str(val - 1),
                        f"Shift integer literal boundary {val} -> {val - 1}",
                    )
                )
        elif isinstance(node, ast.Compare) and len(node.ops) == 1:
            op = node.ops[0]
            seg = _node_source(source, node)
            if seg is not None:
                boundary_swaps: list[tuple[type[ast.cmpop], str, str]] = [
                    (ast.Lt, "<", "<="),
                    (ast.LtE, "<=", "<"),
                    (ast.Gt, ">", ">="),
                    (ast.GtE, ">=", ">"),
                ]
                for op_cls, src_sym, dst_sym in boundary_swaps:
                    if isinstance(op, op_cls) and f" {src_sym} " in seg:
                        proposals.append(
                            (
                                MutantCategory.BOUNDARY_ERROR,
                                node,
                                seg.replace(f" {src_sym} ", f" {dst_sym} ", 1),
                                f"Flip boundary comparison '{src_sym}' -> '{dst_sym}'",
                            )
                        )
                # 2. INCORRECT_CONDITION: ==, !=, is, is not, in, not in
                cond_swaps: list[tuple[type[ast.cmpop], str, str]] = [
                    (ast.Eq, "==", "!="),
                    (ast.NotEq, "!=", "=="),
                    (ast.IsNot, "is not", "is"),
                    (ast.Is, "is", "is not"),
                    (ast.NotIn, "not in", "in"),
                    (ast.In, "in", "not in"),
                ]
                for op_cls, src_sym, dst_sym in cond_swaps:
                    if isinstance(op, op_cls) and f" {src_sym} " in seg:
                        proposals.append(
                            (
                                MutantCategory.INCORRECT_CONDITION,
                                node,
                                seg.replace(f" {src_sym} ", f" {dst_sym} ", 1),
                                f"Invert condition '{src_sym}' -> '{dst_sym}'",
                            )
                        )
                        break

        elif isinstance(node, ast.BoolOp):
            seg = _node_source(source, node)
            if seg is not None:
                if isinstance(node.op, ast.And) and " and " in seg:
                    proposals.append(
                        (
                            MutantCategory.INCORRECT_CONDITION,
                            node,
                            seg.replace(" and ", " or ", 1),
                            "Invert boolean operator 'and' -> 'or'",
                        )
                    )
                elif isinstance(node.op, ast.Or) and " or " in seg:
                    proposals.append(
                        (
                            MutantCategory.INCORRECT_CONDITION,
                            node,
                            seg.replace(" or ", " and ", 1),
                            "Invert boolean operator 'or' -> 'and'",
                        )
                    )
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            inner_seg = _node_source(source, node.operand)
            if inner_seg is not None:
                proposals.append(
                    (
                        MutantCategory.INCORRECT_CONDITION,
                        node,
                        f"({inner_seg})",
                        "Drop logical negation 'not'",
                    )
                )
        elif isinstance(node, ast.If):
            test_seg = _node_source(source, node.test)
            if test_seg is not None and not isinstance(node.test, ast.UnaryOp):
                proposals.append(
                    (
                        MutantCategory.INCORRECT_CONDITION,
                        node.test,
                        f"not ({test_seg})",
                        f"Negate if-condition '{test_seg}'",
                    )
                )

        # 3. INCORRECT_RETURN: alter return expressions
        elif isinstance(node, ast.Return) and node.value is not None:
            ret_seg = _node_source(source, node.value)
            if ret_seg is not None:
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, bool):
                    flipped = "False" if node.value.value else "True"
                    proposals.append(
                        (
                            MutantCategory.INCORRECT_RETURN,
                            node.value,
                            flipped,
                            f"Flip boolean return {node.value.value} -> {flipped}",
                        )
                    )
                else:
                    if ret_seg.strip() != "{}":
                        proposals.append(
                            (
                                MutantCategory.INCORRECT_RETURN,
                                node.value,
                                "{}",
                                f"Replace return value '{ret_seg.splitlines()[0][:40]}' with {{}}",
                            )
                        )
                    if ret_seg.strip() != "None":
                        proposals.append(
                            (
                                MutantCategory.INCORRECT_RETURN,
                                node.value,
                                "None",
                                f"Replace return value '{ret_seg.splitlines()[0][:50]}' with None",
                            )
                        )

        # 4. MISSING_LOGIC: drop individual statements inside functions
        elif (
            isinstance(node, (ast.Assign, ast.AugAssign, ast.Expr, ast.If))
            and not _is_docstring_stmt(node)
            and enclosing_func_id.get(id(node), -1) != -1
        ):
            proposals.append(
                (
                    MutantCategory.MISSING_LOGIC,
                    node,
                    "pass",
                    f"Omit {type(node).__name__} at line {node.lineno} (replace with pass)",
                )
            )

        # 5. INCOMPLETE_IMPLEMENTATION: stub method body or drop dict keys
        if isinstance(node, ast.Dict) and len(node.keys) >= 2:
            # Drop the last key-value entry from returned/constructed dict literal
            last_k = node.keys[-1]
            if last_k is not None:
                kept_pairs: list[str] = []
                for k, v in zip(node.keys[:-1], node.values[:-1], strict=True):
                    if k is None:
                        v_seg = _node_source(source, v)
                        if v_seg:
                            kept_pairs.append(f"**{v_seg}")
                    else:
                        k_seg = _node_source(source, k)
                        v_seg = _node_source(source, v)
                        if k_seg and v_seg:
                            kept_pairs.append(f"{k_seg}: {v_seg}")
                dropped_key = _node_source(source, last_k) or "<key>"
                if kept_pairs and len(kept_pairs) == len(node.keys) - 1:
                    proposals.append(
                        (
                            MutantCategory.INCOMPLETE_IMPLEMENTATION,
                            node,
                            "{" + ", ".join(kept_pairs) + "}",
                            f"Drop key {dropped_key} from dict payload",
                        )
                    )

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn_seg = _node_source(source, node)
            if fn_seg is not None:
                m_hdr = _DEF_WITH_BODY_RE.match(fn_seg)
                if m_hdr:
                    indent = " " * (node.col_offset + 4)
                    proposals.append(
                        (
                            MutantCategory.INCOMPLETE_IMPLEMENTATION,
                            node,
                            f"{m_hdr.group(1)}{indent}return None",
                            f"Truncate {node.name} implementation body to return None",
                        )
                    )

    mutants: list[GeneratedMutant] = []
    seen_hashes: set[str] = set()
    idx = 0

    for category, node, replacement, desc in proposals:
        lineno = int(node.lineno)  # type: ignore[attr-defined]
        col = int(node.col_offset)  # type: ignore[attr-defined]
        end_lineno = int(node.end_lineno)  # type: ignore[attr-defined]
        end_col = int(node.end_col_offset)  # type: ignore[attr-defined]
        try:
            mutated = _replace_span_utf8(source, lineno, col, end_lineno, end_col, replacement)
        except Exception:
            continue
        if mutated == source:
            continue
        digest = hashlib.sha256(mutated.encode("utf-8")).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        patch = _make_unified_diff(file_path, source, mutated)
        if not patch.strip():
            continue

        idx += 1
        fn_id = enclosing_func_id.get(id(node), -1)
        shadow_note = (
            "Shadowed by a subsequent definition of the same name in scope."
            if fn_id in shadowed_ids
            else None
        )
        mutants.append(
            GeneratedMutant(
                mutant_id=f"mut-{idx:03d}-{category.value[:4]}",
                file_path=file_path,
                symbol_name=symbol_map.get(id(node), "<module>"),
                line_number=lineno,
                category=category,
                description=desc,
                mutated_source=mutated,
                patch_text=patch,
                suspected_equivalent_reason=shadow_note,
            )
        )

    return mutants


def compute_exact_added_lines(
    orig_sources: dict[str, str],
    patched_sources: dict[str, str],
) -> dict[str, set[int]]:
    """Compute exact 1-based post-patch line numbers added/modified via difflib SequenceMatcher."""
    added: dict[str, set[int]] = {}
    for rel_path, patched in patched_sources.items():
        orig_lines = orig_sources.get(rel_path, "").splitlines()
        new_lines = patched.splitlines()
        sm = difflib.SequenceMatcher(None, orig_lines, new_lines, autojunk=False)
        touched: set[int] = set()
        for tag, _i1, _i2, j1, j2 in sm.get_opcodes():
            if tag in ("insert", "replace"):
                touched.update(range(j1 + 1, j2 + 1))
        if touched:
            added[rel_path] = touched
    return added


def generate_ast_mutants(
    repo_root: Path,
    patch_text: str,
    *,
    max_mutants: int = 25,
    added_lines_override: dict[str, set[int]] | None = None,
) -> list[GeneratedMutant]:
    """Generate a bounded, category-diverse set of AST mutants for solution.patch."""
    added_lines = (
        added_lines_override
        if added_lines_override is not None
        else parse_added_lines_from_patch(patch_text)
    )
    all_mutants: list[GeneratedMutant] = []
    for rel_path, lines in sorted(added_lines.items()):
        if not rel_path.endswith(".py"):
            continue
        src_file = ensure_within_root(repo_root, Path(rel_path))
        if not src_file.is_file():
            continue
        src_text = src_file.read_text(encoding="utf-8")
        all_mutants.extend(_generate_mutants_for_file(rel_path, src_text, lines))

    if len(all_mutants) <= max_mutants:
        return all_mutants

    # Round-robin across categories so all 5 mutant classes remain represented cleanly
    by_cat: dict[MutantCategory, list[GeneratedMutant]] = {c: [] for c in MutantCategory}
    for m in all_mutants:
        by_cat[m.category].append(m)

    selected: list[GeneratedMutant] = []
    while len(selected) < max_mutants:
        progressed = False
        for cat in MutantCategory:
            bucket = by_cat[cat]
            if bucket and len(selected) < max_mutants:
                selected.append(bucket.pop(0))
                progressed = True
        if not progressed:
            break
    return selected


def _build_recommendation(m: GeneratedMutant) -> str:
    target = f"{m.symbol_name} (line {m.line_number})"
    if m.category == MutantCategory.BOUNDARY_ERROR:
        return f"Add explicit boundary value assertions targeting {target}."
    if m.category == MutantCategory.INCORRECT_CONDITION:
        return f"Add both true and false branch test cases exercising {target}."
    if m.category == MutantCategory.INCORRECT_RETURN:
        return f"Assert exact schema/keys and non-empty values returned by {target}."
    if m.category == MutantCategory.MISSING_LOGIC:
        return f"Verify every field/side-effect produced by {target} rather than existence only."
    return f"Test all optional fields and branches of {target} (not only happy-path defaults)."


def _prepare_isolated_tree(repo_dir: Path, base_commit: str, dest_dir: Path) -> None:
    """Export pinned commit src + pyproject.toml (+ conftest.py) into dest_dir safely."""
    tar_path = dest_dir / "_archive.tar"
    dest_dir.mkdir(parents=True, exist_ok=True)
    archive_paths = ["src", "pyproject.toml"]
    safe_flags = scoped_safe_directory_args(repo_dir)
    has_conftest = run_hidden(
        [
            "git",
            *safe_flags,
            "-C",
            str(repo_dir),
            "cat-file",
            "-e",
            f"{base_commit}:tests/conftest.py",
        ],
        timeout_sec=10.0,
    )
    if has_conftest.returncode == 0:
        archive_paths.append("tests/conftest.py")
    proc = run_hidden(
        [
            "git",
            *safe_flags,
            "-C",
            str(repo_dir),
            "archive",
            "--format=tar",
            "-o",
            str(tar_path),
            base_commit,
            *archive_paths,
        ],
        timeout_sec=30.0,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git archive failed: {proc.stderr or proc.stdout}")
    with tarfile.open(tar_path, "r") as tf:
        tf.extractall(dest_dir, filter="data")
    tar_path.unlink(missing_ok=True)


def _apply_patch_clean(work_dir: Path, patch_text: str) -> None:
    """Apply solution.patch cleanly using git apply inside a plain or initialized dir."""
    patch_file = work_dir / "_solution.patch"
    patch_file.write_text(patch_text, encoding="utf-8", newline="\n")
    proc = run_hidden(
        [
            "git",
            "apply",
            "--ignore-whitespace",
            "--whitespace=nowarn",
            str(patch_file),
        ],
        cwd=work_dir,
        timeout_sec=20.0,
    )
    patch_file.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(f"git apply failed: {(proc.stderr or proc.stdout).strip()}")


def _run_feature_tests_isolated(
    *,
    worker_dir: Path,
    python_exe: Path,
    test_rel_paths: list[str],
    timeout_sec: float,
) -> tuple[int, str, float, bool]:
    """Execute behavioral feature tests inside worker_dir with bounded timeout."""
    env = os.environ.copy()
    src_dir = worker_dir / "src"
    env["PYTHONPATH"] = str(src_dir if src_dir.is_dir() else worker_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["HARBOR_TELEMETRY"] = "0"

    cmd = [str(python_exe), "-B", "-m", "pytest", "-q", *test_rel_paths]
    start = time.monotonic()
    timed_out = False
    proc = subprocess.Popen(
        cmd,
        cwd=worker_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess_creationflags(),
    )
    try:
        out, _ = proc.communicate(timeout=timeout_sec)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        out, _ = proc.communicate()
        rc = -1
    except KeyboardInterrupt:
        proc.kill()
        proc.wait()
        raise
    elapsed = round(time.monotonic() - start, 3)
    return rc, (out or "").strip(), elapsed, timed_out


class MutationRunner:
    """Executes deterministic AST mutations in isolated environments with bounded concurrency."""

    def __init__(self, *, evidence_root: Path, workspaces_root: Path) -> None:
        self.evidence_root = evidence_root.resolve()
        self.workspaces_root = workspaces_root.resolve()
        self.evidence_root.mkdir(parents=True, exist_ok=True)

    def run_task_mutation(
        self,
        task_dir: Path,
        *,
        task_slug: str | None = None,
        workers: int | None = None,
        max_mutants: int = 25,
        timeout_sec: float = 30.0,
        run_id: str | None = None,
        progress_callback: Callable[[str], None] | None = None,
    ) -> MutationReport:
        t0 = time.monotonic()
        resolved_task = task_dir.resolve()
        slug = task_slug or resolved_task.name
        cfg = TaskConfig.model_validate_toml(
            (resolved_task / "task.toml").read_text(encoding="utf-8")
        )
        base_commit = str(cfg.metadata.get("base_commit", ""))
        patch_path = resolved_task / "solution" / "solution.patch"
        patch_text = patch_path.read_text(encoding="utf-8")

        repo_url = str(cfg.metadata.get("repository", ""))
        repo_dir = resolve_workspace_repo(self.workspaces_root, repo_url or None)

        effective_workers = max(1, min(workers or min(4, os.cpu_count() or 2), 8))
        effective_run_id = run_id or (
            f"mut-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:6]}"
        )
        ev_dir = ensure_within_root(
            self.evidence_root, Path(slug) / "mutation" / effective_run_id
        )
        mutants_dir = ev_dir / "mutants"
        mutants_dir.mkdir(parents=True, exist_ok=True)
        report_file = ev_dir / "mutation_report.json"

        python_exe = resolve_repo_test_python(self.workspaces_root, repo_dir)
        test_files = sorted(
            f"tests/{p.name}"
            for p in (resolved_task / "tests").glob("test_*.py")
            if p.is_file()
        )
        if not test_files:
            raise ValueError(f"No feature test_*.py files found in {resolved_task / 'tests'}")

        scratch = Path(tempfile.gettempdir()) / f"rs-mut-{uuid4().hex[:8]}"
        try:
            oracle_dir = scratch / "oracle_base"
            _prepare_isolated_tree(repo_dir, base_commit, oracle_dir)
            touched_paths = list(parse_added_lines_from_patch(patch_text).keys())
            orig_sources = {
                rel: (oracle_dir / rel).read_text(encoding="utf-8")
                for rel in touched_paths
                if rel.endswith(".py") and (oracle_dir / rel).is_file()
            }
            _apply_patch_clean(oracle_dir, patch_text)
            patched_sources = {
                rel: (oracle_dir / rel).read_text(encoding="utf-8")
                for rel in orig_sources
                if (oracle_dir / rel).is_file()
            }
            exact_added_lines = compute_exact_added_lines(orig_sources, patched_sources)
            (oracle_dir / "tests").mkdir(exist_ok=True)
            for p in (resolved_task / "tests").glob("test_*.py"):
                shutil.copy2(p, oracle_dir / "tests" / p.name)

            if progress_callback:
                progress_callback("[oracle] Verifying baseline solution passes before mutating...")
            orc_rc, orc_out, orc_dt, orc_to = _run_feature_tests_isolated(
                worker_dir=oracle_dir,
                python_exe=python_exe,
                test_rel_paths=test_files,
                timeout_sec=timeout_sec,
            )
            orc_counts = parse_pytest_counts(orc_out)
            oracle_ok = (
                orc_rc == 0
                and not orc_to
                and orc_counts["passed"] > 0
                and orc_counts["failed"] == 0
                and orc_counts["error"] == 0
            )
            if not oracle_ok:
                report = MutationReport(
                    run_id=effective_run_id,
                    task_slug=slug,
                    task_dir=str(resolved_task),
                    base_commit=base_commit,
                    oracle_baseline_passed=False,
                    workers=effective_workers,
                    timeout_sec=timeout_sec,
                    duration_sec=round(time.monotonic() - t0, 3),
                    evidence_dir=str(ev_dir),
                    report_path=str(report_file),
                    summary=(
                        f"Aborted: Oracle baseline failed ({orc_dt}s, rc={orc_rc}): "
                        f"{orc_out[-300:]}"
                    ),
                )
                report_file.write_text(report.model_dump_json(indent=2), encoding="utf-8")
                return report

            generated = generate_ast_mutants(
                oracle_dir,
                patch_text,
                max_mutants=max_mutants,
                added_lines_override=exact_added_lines,
            )
            if progress_callback:
                progress_callback(
                    f"[mutagen] Generated {len(generated)} AST mutants; "
                    f"running with {effective_workers} isolated workers..."
                )

            worker_dirs: list[Path] = []
            for wi in range(effective_workers):
                wdir = scratch / f"worker_{wi}"
                shutil.copytree(oracle_dir, wdir)
                worker_dirs.append(wdir)

            slot_lock = threading.Lock()
            free_slots = list(worker_dirs)

            def _evaluate(mutant: GeneratedMutant) -> MutantRecord:
                patch_out = mutants_dir / f"{mutant.mutant_id}.patch"
                patch_out.write_text(mutant.patch_text, encoding="utf-8", newline="\n")

                if mutant.suspected_equivalent_reason is not None:
                    return MutantRecord(
                        mutant_id=mutant.mutant_id,
                        file_path=mutant.file_path,
                        symbol_name=mutant.symbol_name,
                        line_number=mutant.line_number,
                        category=mutant.category,
                        description=mutant.description,
                        status=MutantStatus.SUSPECTED_EQUIVALENT,
                        patch_path=str(patch_out),
                        reason=mutant.suspected_equivalent_reason,
                    )

                try:
                    ast.parse(mutant.mutated_source)
                except SyntaxError as exc:
                    return MutantRecord(
                        mutant_id=mutant.mutant_id,
                        file_path=mutant.file_path,
                        symbol_name=mutant.symbol_name,
                        line_number=mutant.line_number,
                        category=mutant.category,
                        description=mutant.description,
                        status=MutantStatus.INVALID,
                        patch_path=str(patch_out),
                        reason=f"AST syntax error: {exc}",
                    )

                with slot_lock:
                    wdir = free_slots.pop()
                target_file = ensure_within_root(wdir, Path(mutant.file_path))
                orig_text = target_file.read_text(encoding="utf-8")
                try:
                    target_file.write_text(mutant.mutated_source, encoding="utf-8", newline="\n")
                    compile_proc = run_hidden(
                        [str(python_exe), "-B", "-m", "py_compile", str(target_file)],
                        cwd=wdir,
                        timeout_sec=10.0,
                    )
                    if compile_proc.returncode != 0:
                        return MutantRecord(
                            mutant_id=mutant.mutant_id,
                            file_path=mutant.file_path,
                            symbol_name=mutant.symbol_name,
                            line_number=mutant.line_number,
                            category=mutant.category,
                            description=mutant.description,
                            status=MutantStatus.INVALID,
                            patch_path=str(patch_out),
                            reason="py_compile failed",
                            test_output_excerpt=(compile_proc.stderr or compile_proc.stdout)[:400],
                        )

                    rc, out, dt, timed_out = _run_feature_tests_isolated(
                        worker_dir=wdir,
                        python_exe=python_exe,
                        test_rel_paths=test_files,
                        timeout_sec=timeout_sec,
                    )
                finally:
                    target_file.write_text(orig_text, encoding="utf-8", newline="\n")
                    with slot_lock:
                        free_slots.append(wdir)

                excerpt = "\n".join(out.splitlines()[-10:])[:500]
                if timed_out:
                    return MutantRecord(
                        mutant_id=mutant.mutant_id,
                        file_path=mutant.file_path,
                        symbol_name=mutant.symbol_name,
                        line_number=mutant.line_number,
                        category=mutant.category,
                        description=mutant.description,
                        status=MutantStatus.TIMED_OUT,
                        patch_path=str(patch_out),
                        duration_sec=dt,
                        exit_code=rc,
                        reason=f"Timed out after {timeout_sec:.0f}s",
                        test_output_excerpt=excerpt,
                    )

                counts = parse_pytest_counts(out)
                if rc == 0 and counts["failed"] == 0 and counts["error"] == 0:
                    return MutantRecord(
                        mutant_id=mutant.mutant_id,
                        file_path=mutant.file_path,
                        symbol_name=mutant.symbol_name,
                        line_number=mutant.line_number,
                        category=mutant.category,
                        description=mutant.description,
                        status=MutantStatus.SURVIVED,
                        patch_path=str(patch_out),
                        duration_sec=dt,
                        exit_code=rc,
                        reason="All feature behavioral tests passed despite mutation",
                        test_output_excerpt=excerpt,
                    )
                if rc in (2, 3, 4) and counts["passed"] + counts["failed"] == 0:
                    return MutantRecord(
                        mutant_id=mutant.mutant_id,
                        file_path=mutant.file_path,
                        symbol_name=mutant.symbol_name,
                        line_number=mutant.line_number,
                        category=mutant.category,
                        description=mutant.description,
                        status=MutantStatus.INVALID,
                        patch_path=str(patch_out),
                        duration_sec=dt,
                        exit_code=rc,
                        reason=f"Pytest collection/usage error (rc={rc})",
                        test_output_excerpt=excerpt,
                    )
                return MutantRecord(
                    mutant_id=mutant.mutant_id,
                    file_path=mutant.file_path,
                    symbol_name=mutant.symbol_name,
                    line_number=mutant.line_number,
                    category=mutant.category,
                    description=mutant.description,
                    status=MutantStatus.KILLED,
                    patch_path=str(patch_out),
                    duration_sec=dt,
                    exit_code=rc,
                    reason=(
                        f"Detected by tests (failed={counts['failed']}, "
                        f"errors={counts['error']}, rc={rc})"
                    ),
                    test_output_excerpt=excerpt,
                )

            records_by_id: dict[str, MutantRecord] = {}
            with ThreadPoolExecutor(max_workers=effective_workers) as pool:
                pending: set[Future[MutantRecord]] = {
                    pool.submit(_evaluate, m) for m in generated
                }
                completed = 0
                try:
                    while pending:
                        done, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                        for fut in done:
                            rec = fut.result()
                            records_by_id[rec.mutant_id] = rec
                            completed += 1
                            if progress_callback:
                                progress_callback(
                                    f"[{completed}/{len(generated)}] {rec.mutant_id} "
                                    f"({rec.category.value}) -> {rec.status.value.upper()} "
                                    f"({rec.duration_sec:.2f}s): {rec.description}"
                                )
                except KeyboardInterrupt:
                    for fut in pending:
                        fut.cancel()
                    raise

            records = [records_by_id[m.mutant_id] for m in generated]
            killed = sum(1 for r in records if r.status == MutantStatus.KILLED)
            survived = sum(1 for r in records if r.status == MutantStatus.SURVIVED)
            invalid = sum(1 for r in records if r.status == MutantStatus.INVALID)
            timed_out = sum(1 for r in records if r.status == MutantStatus.TIMED_OUT)
            equiv = sum(1 for r in records if r.status == MutantStatus.SUSPECTED_EQUIVALENT)
            executed = killed + survived
            effective_total = killed + survived + timed_out
            score_exec = round(killed / executed, 4) if executed > 0 else 0.0
            score_strict = round(killed / effective_total, 4) if effective_total > 0 else 0.0

            weaknesses = [
                TestWeakness(
                    mutant_id=m.mutant_id,
                    category=m.category,
                    file_path=m.file_path,
                    symbol_name=m.symbol_name,
                    line_number=m.line_number,
                    description=m.description,
                    recommendation=_build_recommendation(m),
                )
                for m, r in zip(generated, records, strict=True)
                if r.status == MutantStatus.SURVIVED
            ]

            duration_sec = round(time.monotonic() - t0, 3)
            summary = (
                f"Mutation score={score_exec:.2%} (killed={killed}, survived={survived}, "
                f"invalid={invalid}, timed_out={timed_out}, suspected_equivalent={equiv}, "
                f"total={len(records)}) in {duration_sec:.2f}s"
            )
            report = MutationReport(
                run_id=effective_run_id,
                task_slug=slug,
                task_dir=str(resolved_task),
                base_commit=base_commit,
                oracle_baseline_passed=True,
                total_mutants=len(records),
                killed=killed,
                survived=survived,
                invalid=invalid,
                timed_out=timed_out,
                suspected_equivalent=equiv,
                effective_total=effective_total,
                mutation_score_killed_over_executed=score_exec,
                mutation_score_strict=score_strict,
                workers=effective_workers,
                timeout_sec=timeout_sec,
                duration_sec=duration_sec,
                mutants=records,
                weaknesses=weaknesses,
                evidence_dir=str(ev_dir),
                report_path=str(report_file),
                summary=summary,
            )
            report_file.write_text(report.model_dump_json(indent=2), encoding="utf-8")
            return report
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
