"""Tests for Git repository ingestion, commit pinning, and isolated worktrees."""

from __future__ import annotations

from pathlib import Path

import pytest
from reposmith.config import DEFAULT_BASE_COMMIT, DEFAULT_UPSTREAM_URL
from reposmith.sandbox.git_workspace import (
    GitWorkspaceError,
    GitWorkspaceManager,
    meaningful_status,
    resolve_workspace_repo,
)

CLICK_WS = Path(__file__).resolve().parent.parent / "workspaces" / "click"


def test_editable_install_artifacts_do_not_make_a_checkout_dirty() -> None:
    status = "\n".join(
        [
            "?? src/markupsafe/_speedups.cp313-win_amd64.pyd",
            "?? src/markupsafe/__pycache__/__init__.cpython-313.pyc",
            " M src/markupsafe/__init__.py",
        ]
    )
    assert meaningful_status(status) == " M src/markupsafe/__init__.py"
    assert meaningful_status("?? src/markupsafe/_speedups.cp313-win_amd64.pyd") == ""


def test_rejects_unapproved_repository(tmp_path: Path) -> None:
    mgr = GitWorkspaceManager(tmp_path)
    with pytest.raises(GitWorkspaceError, match="not in approved list"):
        mgr.ensure_pinned_clone(
            upstream_url="https://github.com/pallets/flask",
            base_commit=DEFAULT_BASE_COMMIT,
            workspace_dir=Path("flask"),
        )


def test_rejects_invalid_commit_sha(tmp_path: Path) -> None:
    mgr = GitWorkspaceManager(tmp_path)
    with pytest.raises(GitWorkspaceError, match="40-char hex SHA"):
        mgr.ensure_pinned_clone(
            upstream_url=DEFAULT_UPSTREAM_URL,
            base_commit="8.5.1",
            workspace_dir=Path("click"),
        )


def test_resolve_workspace_repo_prefers_named_checkout(tmp_path: Path) -> None:
    click = tmp_path / "click"
    other = tmp_path / "markupsafe"
    click.mkdir()
    other.mkdir()
    assert resolve_workspace_repo(tmp_path, "https://github.com/pallets/click") == click
    assert resolve_workspace_repo(tmp_path, "https://github.com/pallets/markupsafe") == other


def test_rejects_workspace_path_traversal(tmp_path: Path) -> None:
    mgr = GitWorkspaceManager(tmp_path)
    with pytest.raises(ValueError, match="escapes trusted root"):
        mgr.resolve_workspace_path(Path("../outside"))


def test_run_git_passes_scoped_safe_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import subprocess

    from reposmith.sandbox import git_workspace

    seen: list[list[str]] = []

    def _fake_run_hidden(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="ok\n", stderr="")

    monkeypatch.setattr(git_workspace, "run_hidden", _fake_run_hidden)
    out = git_workspace._run_git(["status"], cwd=tmp_path)
    assert out == "ok"
    expected_flag = f"safe.directory={tmp_path.resolve().as_posix()}"
    assert seen == [["git", "-c", expected_flag, "status"]]
    assert "safe.directory=*" not in seen[0]


@pytest.mark.skipif(not (CLICK_WS / ".git").exists(), reason="Click workspace not cloned")
def test_click_pinned_snapshot_and_isolated_worktree(tmp_path: Path) -> None:
    workspaces_root = CLICK_WS.parent
    mgr = GitWorkspaceManager(workspaces_root)
    snapshot = mgr.ensure_pinned_clone(
        upstream_url=DEFAULT_UPSTREAM_URL,
        base_commit=DEFAULT_BASE_COMMIT,
        workspace_dir=Path("click"),
    )
    assert snapshot.base_commit == DEFAULT_BASE_COMMIT
    assert len(snapshot.tree_hash) == 40
    assert snapshot.license_name == "BSD-3-Clause"
    assert snapshot.python_requires == ">=3.10"

    wt_rel = Path(f"test-wt-{tmp_path.name}")
    wt_path = mgr.create_isolated_worktree(
        base_repo_dir=Path("click"),
        worktree_dir=wt_rel,
        base_commit=DEFAULT_BASE_COMMIT,
    )
    try:
        assert (wt_path / "src" / "click" / "__init__.py").is_file()
    finally:
        mgr.remove_isolated_worktree(base_repo_dir=Path("click"), worktree_dir=wt_rel)
        assert not wt_path.exists()
