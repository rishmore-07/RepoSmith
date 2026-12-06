"""Safe edit application, patch generation, and isolated pytest execution."""

from __future__ import annotations

import ast
import hashlib
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

from reposmith.agents.contracts import CodeEditOp
from reposmith.sandbox.subprocess_utils import run_hidden
from reposmith.schemas import ensure_within_root


class WorktreeOpError(RuntimeError):
    """Raised when an edit, patch, or isolated execution fails safely."""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def inspect_python_symbols(source: str) -> list[tuple[str, int, int]]:
    """Return AST-resolved `(qualified_name, start_line, end_line)` 1-based inclusive spans."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    spans: list[tuple[str, int, int]] = []
    last_import_end = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node.end_lineno:
            last_import_end = max(last_import_end, node.end_lineno)
    if last_import_end > 0:
        spans.append(("__imports__", 1, last_import_end))

    def _node_span(node: ast.AST) -> tuple[int, int]:
        start = getattr(node, "lineno", 1)
        decs = getattr(node, "decorator_list", ())
        if decs:
            start = min(start, min(d.lineno for d in decs))
        end = getattr(node, "end_lineno", start) or start
        return start, end

    def _visit(body: list[ast.stmt], prefix: str) -> None:
        for stmt in body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
                start, end = _node_span(stmt)
                spans.append((qname, start, end))
                if isinstance(stmt, ast.ClassDef):
                    _visit(stmt.body, qname)

    _visit(tree.body, "")
    total_lines = len(source.splitlines())
    if total_lines > 0:
        spans.append(("__module__", 1, total_lines))
    return spans


def resolve_ast_symbol_span(source: str, qualified_symbol: str) -> tuple[int, int]:
    """Resolve 1-based inclusive AST line span `(start, end)` for `qualified_symbol`."""
    sym = qualified_symbol.strip()
    if not sym:
        raise WorktreeOpError("Symbol name must not be empty.")
    spans = inspect_python_symbols(source)
    for name, start, end in spans:
        if name == sym:
            return start, end
    # Fallback unique suffix match for method names like `write_usage`
    suffix_matches = [
        (name, start, end)
        for name, start, end in spans
        if name.endswith(f".{sym}") and name not in {"__imports__", "__module__"}
    ]
    if len(suffix_matches) == 1:
        _, start, end = suffix_matches[0]
        return start, end
    available = [name for name, _, _ in spans if not name.startswith("__")][:25]
    raise WorktreeOpError(
        f"AST symbol {sym!r} not found; available symbols sample: {available}"
    )


def extract_symbol_source_context(
    worktree_dir: Path,
    rel_paths: list[str],
    target_symbols: list[str],
    *,
    max_chars: int = 9_000,
) -> str:
    """Return AST symbol tables and verbatim source spans for candidate target files."""
    chunks: list[str] = []
    used = 0
    seen_files: set[str] = set()
    wanted = {s.strip() for s in target_symbols if s.strip()}

    for raw_rel in rel_paths:
        rel = raw_rel.replace("\\", "/").lstrip("/")
        if rel in seen_files or not rel.endswith(".py"):
            continue
        seen_files.add(rel)
        fpath = (worktree_dir / rel).resolve()
        if not fpath.is_file():
            continue
        source = fpath.read_text(encoding="utf-8", errors="ignore")
        lines = source.splitlines()
        spans = inspect_python_symbols(source)
        outline_lines = [
            f"  - {name}: L{start}-L{end}"
            for name, start, end in spans
            if name != "__module__"
        ]
        header = f"### AST Symbol Outline of {rel} ({len(lines)} lines)\n" + "\n".join(
            outline_lines[:60]
        )
        selected_blocks: list[str] = []
        matched_spans: list[tuple[str, int, int]] = []
        expanded_wanted = set(wanted)
        for w in wanted:
            if "." not in w:
                expanded_wanted.add(f"{w}.__init__")
        for name, start, end in spans:
            if name == "__module__":
                continue
            leaf = name.split(".")[-1]
            if (
                name == "__imports__"
                or name in expanded_wanted
                or leaf in wanted
                or any(name.startswith(f"{w}.") and leaf == "__init__" for w in wanted)
            ):
                matched_spans.append((name, start, end))
        if len(matched_spans) <= 1 and len(lines) <= 220:
            selected_blocks.append(f"```python\n{source}\n```")
        else:
            for name, start, end in matched_spans[:6]:
                s_idx = max(0, start - 1)
                e_idx = min(len(lines), min(end, s_idx + 90))
                snippet = "\n".join(lines[s_idx:e_idx])
                selected_blocks.append(
                    f"Symbol `{name}` (L{s_idx + 1}-L{e_idx}):\n```python\n{snippet}\n```"
                )
        block = f"{header}\n\n" + "\n\n".join(selected_blocks)
        if used + len(block) > max_chars and chunks:
            break
        chunks.append(block[: max(0, max_chars - used)])
        used += len(block)
    return "\n\n".join(chunks)


def _apply_ast_symbol_edit(original: str, edit: CodeEditOp, rel_norm: str) -> str:
    """Apply a deterministic AST symbol-span edit without fragile text matching."""
    if not original.strip() and edit.action == "append_module":
        return textwrap.dedent(edit.content.strip("\n")) + "\n"

    orig_lines = original.splitlines()
    if edit.action == "append_module":
        addition = textwrap.dedent(edit.content.strip("\n"))
        return "\n".join([*orig_lines, "", "", addition]).rstrip() + "\n"

    sym = (edit.symbol or edit.target).strip()
    start_line, end_line = resolve_ast_symbol_span(original, sym)
    start_idx = start_line - 1
    anchor_line = orig_lines[start_idx]
    base_indent = anchor_line[: len(anchor_line) - len(anchor_line.lstrip(" \t"))]

    if edit.action == "replace_symbol":
        body_dedented = textwrap.dedent(edit.content.strip("\n"))
        indented_body = textwrap.indent(body_dedented, base_indent)
        new_lines = [*orig_lines[:start_idx], *indented_body.splitlines(), *orig_lines[end_line:]]
        return "\n".join(new_lines) + "\n"

    if edit.action == "insert_after_symbol":
        body_dedented = textwrap.dedent(edit.content.strip("\n"))
        indented_body = textwrap.indent(body_dedented, base_indent)
        new_lines = [
            *orig_lines[:end_line],
            "",
            *indented_body.splitlines(),
            *orig_lines[end_line:],
        ]
        return "\n".join(new_lines) + "\n"

    if edit.action == "insert_method":
        # Infer child method indent inside target class span
        child_indent = f"{base_indent}    "
        for line in orig_lines[start_idx + 1 : end_line]:
            stripped = line.lstrip(" \t")
            if stripped and not stripped.startswith("#"):
                cand = line[: len(line) - len(stripped)]
                if len(cand) > len(base_indent):
                    child_indent = cand
                    break
        body_dedented = textwrap.dedent(edit.content.strip("\n"))
        indented_body = textwrap.indent(body_dedented, child_indent)
        new_lines = [
            *orig_lines[:end_line],
            "",
            *indented_body.splitlines(),
            *orig_lines[end_line:],
        ]
        return "\n".join(new_lines) + "\n"

    raise WorktreeOpError(f"Unsupported AST symbol edit action {edit.action!r} in {rel_norm}")


def _resolve_unique_target(original: str, target: str, rel_norm: str) -> str:
    """Resolve exact unique target substring, falling back only to unique stripped-line block."""
    count = original.count(target)
    if count == 1:
        return target
    if count > 1:
        raise WorktreeOpError(
            f"Target snippet matched {count} times in {rel_norm}; must be unique."
        )

    orig_lines = original.splitlines()
    tgt_lines = target.replace("\r\n", "\n").splitlines()
    if tgt_lines:
        tgt_stripped = [ln.strip() for ln in tgt_lines]
        matches = [
            i
            for i in range(len(orig_lines) - len(tgt_stripped) + 1)
            if [ln.strip() for ln in orig_lines[i : i + len(tgt_stripped)]] == tgt_stripped
        ]
        if len(matches) == 1:
            start_idx = matches[0]
            return "\n".join(orig_lines[start_idx : start_idx + len(tgt_stripped)])
        if len(matches) > 1:
            raise WorktreeOpError(
                f"Target snippet matched {len(matches)} whitespace-normalized blocks in "
                f"{rel_norm}; must be unique."
            )
    raise WorktreeOpError(f"Target snippet not found in {rel_norm}: {target[:80]!r}")


def apply_code_edits(
    worktree_dir: Path,
    edits: list[CodeEditOp],
    *,
    allowed_prefixes: tuple[str, ...],
) -> list[str]:
    """Apply bounded CodeEditOp items atomically with AST syntax validation & rollback."""
    root = worktree_dir.resolve()
    modified: list[str] = []
    snapshots: dict[Path, bytes | None] = {}

    try:
        for edit in edits:
            rel_norm = edit.file_path.replace("\\", "/").lstrip("/")
            if not any(rel_norm.startswith(prefix) for prefix in allowed_prefixes):
                raise WorktreeOpError(
                    f"Edit path {rel_norm!r} outside allowed prefixes {allowed_prefixes}"
                )
            target_path = ensure_within_root(root, Path(rel_norm))
            if target_path not in snapshots:
                snapshots[target_path] = (
                    target_path.read_bytes() if target_path.is_file() else None
                )

            if edit.action == "create":
                target_path.parent.mkdir(parents=True, exist_ok=True)
                updated = edit.content
            else:
                if not target_path.is_file():
                    raise WorktreeOpError(f"Target file does not exist: {rel_norm}")
                original = target_path.read_text(encoding="utf-8")
                if edit.action in {
                    "replace_symbol",
                    "insert_after_symbol",
                    "insert_method",
                    "append_module",
                }:
                    updated = _apply_ast_symbol_edit(original, edit, rel_norm)
                else:
                    if not edit.target:
                        raise WorktreeOpError(
                            f"Edit action {edit.action!r} requires non-empty target"
                        )
                    actual_target = _resolve_unique_target(original, edit.target, rel_norm)
                    if edit.action == "replace":
                        updated = original.replace(actual_target, edit.content, 1)
                    else:  # insert_after
                        updated = original.replace(
                            actual_target, f"{actual_target}{edit.content}", 1
                        )

            if rel_norm.endswith(".py"):
                try:
                    ast.parse(updated, filename=rel_norm)
                except SyntaxError as exc:
                    raise WorktreeOpError(
                        f"AST syntax validation failed on {rel_norm}: {exc.msg} (line {exc.lineno})"
                    ) from exc

            target_path.write_text(updated, encoding="utf-8")
            if rel_norm not in modified:
                modified.append(rel_norm)
    except Exception:
        # Atomic rollback of all touched/created files
        for path, orig_bytes in snapshots.items():
            if orig_bytes is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(orig_bytes)
        raise

    return modified


def generate_git_diff(worktree_dir: Path) -> str:
    """Return unified git diff (including newly created source files, excluding bytecode)."""
    for pycache in worktree_dir.rglob("__pycache__"):
        if pycache.is_dir():
            for child in pycache.rglob("*"):
                if child.is_file():
                    child.unlink(missing_ok=True)
            pycache.rmdir()

    run_hidden(["git", "add", "-N", "--", ".", ":!*.pyc", ":!*__pycache__*"], cwd=worktree_dir)
    proc = run_hidden(["git", "diff", "--", ".", ":!*.pyc", ":!*__pycache__*"], cwd=worktree_dir)
    if proc.returncode != 0:
        raise WorktreeOpError(f"git diff failed: {proc.stderr or proc.stdout}")
    return proc.stdout


def validate_patch_applies(worktree_dir: Path, patch_text: str) -> None:
    """Verify a unified git patch applies cleanly (`git apply --check`) without mutating files."""
    if not patch_text.strip():
        raise WorktreeOpError("Generated patch is empty.")
    proc = run_hidden(
        ["git", "apply", "--check", "--whitespace=nowarn", "-"],
        cwd=worktree_dir,
        input_text=patch_text,
    )
    if proc.returncode != 0:
        raise WorktreeOpError(f"git apply --check failed: {(proc.stderr or proc.stdout).strip()}")


def apply_patch_in_worktree(worktree_dir: Path, patch_text: str) -> None:
    """Apply a unified git patch cleanly inside worktree_dir."""
    proc = run_hidden(
        ["git", "apply", "--whitespace=nowarn", "-"],
        cwd=worktree_dir,
        input_text=patch_text,
    )
    if proc.returncode != 0:
        raise WorktreeOpError(f"git apply failed: {(proc.stderr or proc.stdout).strip()}")


def resolve_repo_test_python(workspaces_root: Path, repo_dir: Path) -> Path:
    """Locate a pytest interpreter for one pinned repository checkout."""
    name = repo_dir.name
    candidates = [
        workspaces_root / f".{name}-venv" / "Scripts" / "python.exe",
        workspaces_root / f".{name}-venv" / "bin" / "python",
    ]
    if name == "click":
        candidates = [
            workspaces_root / ".click-venv" / "Scripts" / "python.exe",
            workspaces_root / ".click-venv" / "bin" / "python",
            *candidates,
        ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return Path(sys.executable)


def resolve_click_test_python(workspaces_root: Path) -> Path:
    """Locate the isolated pytest interpreter for Click worktree verification."""
    return resolve_repo_test_python(workspaces_root, workspaces_root / "click")


def run_pytest_in_worktree(
    *,
    worktree_dir: Path,
    python_exe: Path,
    targets: list[str],
    collect_only: bool = False,
    verbose: bool = False,
    timeout_sec: float = 90.0,
) -> tuple[int, str]:
    """Run pytest inside worktree_dir with PYTHONPATH forcing worktree src/ first."""
    env = os.environ.copy()
    src_dir = worktree_dir / "src"
    python_path_entry = str(src_dir if src_dir.is_dir() else worktree_dir)
    env["PYTHONPATH"] = python_path_entry
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    cmd = [str(python_exe), "-m", "pytest"]
    if collect_only:
        cmd.extend(["--collect-only", "-q"])
    elif verbose:
        cmd.append("-v")
    else:
        cmd.append("-q")
    cmd.extend(targets)

    try:
        proc = run_hidden(cmd, cwd=worktree_dir, env=env, timeout_sec=timeout_sec)
    except subprocess.TimeoutExpired as exc:
        raise WorktreeOpError(f"pytest timed out after {timeout_sec}s") from exc

    output = f"{proc.stdout}\n{proc.stderr}".strip()
    return proc.returncode, output


_SUMMARY_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|error|errors|skipped|xfailed|xpassed)")


def parse_pytest_counts(output: str) -> dict[str, int]:
    """Extract summary counts from pytest `-q` output."""
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    for num_str, label in _SUMMARY_COUNT_RE.findall(output):
        key = "error" if label == "errors" else label
        if key in counts:
            counts[key] += int(num_str)
    return counts


def parse_collected_node_ids(collect_output: str) -> list[str]:
    """Extract pytest node IDs from `pytest --collect-only -q` output."""
    ids: list[str] = []
    for raw_line in collect_output.splitlines():
        line = raw_line.strip()
        if "::" in line and not line.startswith(("=", "-", "<", "ERROR", "WARNING")):
            ids.append(line.replace("\\", "/"))
    return ids
