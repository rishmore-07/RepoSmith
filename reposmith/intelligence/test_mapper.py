"""Test discovery and bidirectional source-to-test relationship mapping."""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from pathlib import Path

from reposmith.intelligence.models import (
    ModuleSummary,
    PublicApiEntry,
    TestCaseInfo,
    TestMapping,
)


def _split_identifier_tokens(name: str) -> set[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return {tok.lower() for tok in spaced.split("_") if len(tok) >= 3}


def _collect_test_references(tree: ast.AST, package_name: str) -> tuple[list[str], set[str]]:
    imported_mods: set[str] = set()
    referenced: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == package_name or alias.name.startswith(f"{package_name}."):
                    imported_mods.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module == package_name or node.module.startswith(f"{package_name}."):
                imported_mods.add(node.module)
                for alias in node.names:
                    referenced.add(alias.name)
        elif isinstance(node, ast.Attribute):
            referenced.add(node.attr)
        elif isinstance(node, ast.Name):
            referenced.add(node.id)
    return sorted(imported_mods), referenced


def map_tests(
    *,
    repo_root: Path,
    package_name: str,
    modules: list[ModuleSummary],
    public_api: list[PublicApiEntry],
) -> TestMapping:
    """Discover pytest test files/cases and map them to source modules and public symbols."""
    tests_dir = repo_root / "tests"
    if not tests_dir.is_dir():
        return TestMapping()

    test_files = sorted(
        p
        for p in tests_dir.rglob("*.py")
        if "__pycache__" not in p.parts
        and (p.name.startswith("test_") or p.name.endswith("_test.py"))
    )

    public_short_names = {entry.short_name: entry for entry in public_api}
    module_tokens: dict[str, set[str]] = {}
    for mod in modules:
        leaf = mod.module_name.split(".")[-1].lstrip("_")
        toks = _split_identifier_tokens(leaf)
        for cls in mod.classes:
            if cls.is_public:
                toks.add(cls.name.lower())
        for fn in mod.functions:
            if fn.is_public:
                toks.add(fn.name.lower())
        module_tokens[mod.module_name] = toks

    test_cases: list[TestCaseInfo] = []
    source_to_tests: dict[str, set[str]] = defaultdict(set)
    symbol_to_tests: dict[str, set[str]] = defaultdict(set)

    for tf in test_files:
        rel_file = tf.relative_to(repo_root).as_posix()
        try:
            tree = ast.parse(tf.read_text(encoding="utf-8"), filename=str(tf))
        except SyntaxError:
            continue

        file_imports, file_refs = _collect_test_references(tree, package_name)
        file_stem_tokens = _split_identifier_tokens(tf.stem.removeprefix("test_"))
        parent_stem_tokens = _split_identifier_tokens(tf.parent.name.removeprefix("test_"))
        path_tokens = file_stem_tokens | parent_stem_tokens

        matched_modules: set[str] = {imp for imp in file_imports if imp in module_tokens}
        for mod in modules:
            leaf = mod.module_name.split(".")[-1].lstrip("_").lower()
            if leaf in path_tokens or (path_tokens & module_tokens[mod.module_name]):
                matched_modules.add(mod.module_name)

        discovered_nodes: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str | None]] = []
        for stmt in tree.body:
            if (
                isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef))
                and stmt.name.startswith("test_")
            ):
                discovered_nodes.append((stmt, None))
            elif isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
                for item in stmt.body:
                    if (
                        isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and item.name.startswith("test_")
                    ):
                        discovered_nodes.append((item, stmt.name))

        for node, class_name in discovered_nodes:
            node_id = (
                f"{rel_file}::{class_name}::{node.name}"
                if class_name
                else f"{rel_file}::{node.name}"
            )
            _, fn_refs = _collect_test_references(node, package_name)
            combined_refs = fn_refs | file_refs
            matched_public = sorted(
                sym
                for sym in public_short_names
                if sym in combined_refs or sym.lower() in path_tokens
            )
            for sym in matched_public:
                entry = public_short_names[sym]
                symbol_to_tests[entry.public_name].add(node_id)
                source_to_tests[entry.defined_in_module].add(rel_file)
            for mod_name in matched_modules:
                source_to_tests[mod_name].add(rel_file)

            test_cases.append(
                TestCaseInfo(
                    node_id=node_id,
                    name=node.name,
                    file_path=rel_file,
                    start_line=node.lineno,
                    end_line=node.end_lineno or node.lineno,
                    decorators=[ast.unparse(d) for d in node.decorator_list],
                    imported_modules=file_imports,
                    referenced_symbols=matched_public[:20],
                )
            )

    untested = sorted(
        entry.public_name
        for entry in public_api
        if entry.public_name not in symbol_to_tests
    )

    return TestMapping(
        test_files=[tf.relative_to(repo_root).as_posix() for tf in test_files],
        total_test_functions=len(test_cases),
        source_to_tests={k: sorted(v) for k, v in sorted(source_to_tests.items())},
        symbol_to_tests={k: sorted(v) for k, v in sorted(symbol_to_tests.items())},
        untested_public_symbols=untested,
        test_cases=test_cases,
    )
