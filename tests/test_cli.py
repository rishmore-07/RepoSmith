"""Tests for RepoSmith CLI commands."""

from __future__ import annotations

from reposmith.cli import app
from typer.testing import CliRunner

runner = CliRunner()


def test_cli_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "reposmith" in result.stdout


def test_cli_check_env_runs() -> None:
    result = runner.invoke(app, ["check-env"])
    assert result.exit_code == 0
    assert "Harbor" in result.stdout
    assert "0.25.0" in result.stdout


def test_cli_replay_report_export_help() -> None:
    for sub, flag in (
        ("replay", "--tasks-dir"),
        ("report", "--out-dir"),
        ("export", "--verify-harbor"),
        ("generate", "--improve-tests"),
    ):
        result = runner.invoke(app, [sub, "--help"])
        assert result.exit_code == 0
        assert flag in result.stdout


def test_cli_validate_help() -> None:
    result = runner.invoke(app, ["validate", "--help"])
    assert result.exit_code == 0
    assert "--repeats" in result.stdout
    assert "--no-delete" in result.stdout
    assert "--keep-containers" in result.stdout


def test_cli_mutate_help() -> None:
    result = runner.invoke(app, ["mutate", "--help"])
    assert result.exit_code == 0
    assert "--workers" in result.stdout
    assert "--max-mutants" in result.stdout
    assert "--timeout-sec" in result.stdout


def test_cli_improve_help() -> None:
    result = runner.invoke(app, ["improve", "--help"])
    assert result.exit_code == 0
    assert "--target-score" in result.stdout
    assert "--max-iterations" in result.stdout
    assert "--harbor" in result.stdout


def test_cli_generate_help() -> None:
    result = runner.invoke(app, ["generate", "--help"])
    assert result.exit_code == 0
    assert "--max-tasks" in result.stdout
    assert "--resume" in result.stdout
