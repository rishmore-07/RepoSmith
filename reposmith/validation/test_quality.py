"""Static checks that reject tests which cannot fail for the reason they name."""

from __future__ import annotations

import ast


def tautological_assert_messages(source: str) -> list[str]:
    """Return human-readable descriptions of assertions that are always true."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    messages: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assert) and _or_membership_is_tautology(node.test):
            messages.append(
                f"line {node.lineno}: `assert A not in x or A in x` is always true. "
                "A unicode escape such as '\\u003c' is the same character as '<'. "
                "Assert the exact escaped text instead."
            )
    return messages


def _string_literal(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _or_membership_is_tautology(test: ast.AST) -> bool:
    if not isinstance(test, ast.BoolOp) or not isinstance(test.op, ast.Or):
        return False
    present: set[str] = set()
    absent: set[str] = set()
    for value in test.values:
        if not isinstance(value, ast.Compare) or len(value.ops) != 1:
            continue
        needle = _string_literal(value.left)
        if needle is None:
            continue
        if isinstance(value.ops[0], ast.NotIn):
            absent.add(needle)
        elif isinstance(value.ops[0], ast.In):
            present.add(needle)
    return bool(present & absent)
