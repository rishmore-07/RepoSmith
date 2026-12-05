"""Safe cross-platform subprocess helpers (no shell interpolation, no Windows console pop-ups)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def subprocess_creationflags() -> int:
    """Return Windows creationflags that suppress unwanted console/Windows Terminal pop-ups."""
    if sys.platform == "win32":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0


def windows_safe_path(path: Path) -> Path:
    """Apply extended-length prefix on Windows when path exceeds 240 chars to avoid WinError 206."""
    resolved = path.resolve()
    if sys.platform != "win32":
        return resolved
    raw = str(resolved)
    if len(raw) < 240 or raw.startswith("\\\\?\\"):
        return resolved
    if raw.startswith("\\\\"):
        unc_tail = raw.lstrip("\\")
        return Path(f"\\\\?\\UNC\\{unc_tail}")
    return Path(f"\\\\?\\{raw}")


def run_hidden(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    timeout_sec: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess safely without shell interpolation or stray terminal windows."""
    if input_text is not None:
        return subprocess.run(
            cmd,
            cwd=cwd,
            env=env,
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            creationflags=subprocess_creationflags(),
            check=False,
        )
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
        creationflags=subprocess_creationflags(),
        check=False,
    )
