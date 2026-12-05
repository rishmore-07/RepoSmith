"""Static repository security hygiene checks."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def test_gitignore_protects_secrets_and_workspaces() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for required in (".env", ".venv/", "workspaces/", "outputs/"):
        assert required in gitignore


def test_no_literal_secrets_in_source_tree() -> None:
    for folder in ("reposmith", "tests", ".github"):
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if (
                not path.is_file()
                or "__pycache__" in path.parts
                or path.name == "test_security_hygiene.py"
            ):
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            for pattern in _SECRET_PATTERNS:
                assert not pattern.search(text), f"Potential secret pattern in {path}"
