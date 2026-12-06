"""Tests for RepoSmith CLI commands with deterministic ANSI/terminal normalization."""

from __future__ import annotations

import re

from reposmith.cli import app
from typer.testing import CliRunner

runner = CliRunner()

_ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\][^\x07]*\x07|\[[0-9;?]*[ -/]*[@-~])")
_PLAIN_CLI_ENV = {
    "NO_COLOR": "1",
    "FORCE_COLOR": "",
    "PY_COLORS": "0",
    "GITHUB_ACTIONS": "",
    "TERM": "dumb",
    "COLUMNS": "160",
    "TERMINAL_WIDTH": "160",
}


def _strip_ansi(text: str) -> str:
    return _ANSI_ESCAPE_RE.sub("", text)


def _invoke_plain(args: list[str], *, env_override: dict[str, str] | None = None) -> str:
    env = {**_PLAIN_CLI_ENV, **(env_override or {})}
    result = runner.invoke(app, args, env=env)
    assert result.exit_code == 0, f"CLI {args} exited {result.exit_code}: {result.output}"
    return _strip_ansi(result.stdout)


def test_cli_version() -> None:
    out = _invoke_plain(["version"])
    assert "reposmith" in out


def test_cli_check_env_runs() -> None:
    out = _invoke_plain(["check-env"])
    assert "Harbor" in out
    assert "0.25.0" in out


def test_cli_replay_report_export_help() -> None:
    for sub, flag in (
        ("replay", "--tasks-dir"),
        ("report", "--out-dir"),
        ("export", "--verify-harbor"),
        ("generate", "--improve-tests"),
    ):
        out = _invoke_plain([sub, "--help"])
        assert flag in out


def test_cli_validate_help() -> None:
    out = _invoke_plain(["validate", "--help"])
    assert "--repeats" in out
    assert "--no-delete" in out
    assert "--keep-containers" in out


def test_cli_mutate_help() -> None:
    out = _invoke_plain(["mutate", "--help"])
    assert "--workers" in out
    assert "--max-mutants" in out
    assert "--timeout-sec" in out


def test_cli_improve_help() -> None:
    out = _invoke_plain(["improve", "--help"])
    assert "--target-score" in out
    assert "--max-iterations" in out
    assert "--harbor" in out


def test_cli_generate_help() -> None:
    out = _invoke_plain(["generate", "--help"])
    assert "--max-tasks" in out
    assert "--resume" in out


def test_cli_help_ansi_normalization_under_github_actions_env() -> None:
    """Verify ANSI-formatted Rich help output normalizes cleanly when CI env forces color."""
    ci_color_env = {
        "GITHUB_ACTIONS": "true",
        "FORCE_COLOR": "1",
        "NO_COLOR": "",
        "TERM": "xterm-256color",
        "COLUMNS": "160",
        "TERMINAL_WIDTH": "160",
    }
    raw_res = runner.invoke(app, ["replay", "--help"], env=ci_color_env)
    assert raw_res.exit_code == 0
    clean = _strip_ansi(raw_res.stdout)
    assert "\x1b[" not in clean
    assert "--tasks-dir" in clean
    assert "--skip-unchanged" in clean
