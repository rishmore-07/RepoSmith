"""Safe Git repository ingestion, immutable commit pinning, and isolated workspaces."""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path

from reposmith.config import APPROVED_UPSTREAM_REPOS
from reposmith.sandbox.subprocess_utils import run_hidden
from reposmith.schemas import RepositorySnapshot, ensure_within_root

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
_UNTRACKED_BUILD_ARTIFACT = re.compile(
    r"(^|/)(__pycache__/|[^/]+\.(?:pyd|so|pyc)$|[^/]+\.egg-info/)"
)


def meaningful_status(porcelain: str) -> str:
    """Drop untracked compiler and editable-install artifacts from git status.

    ``pip install -e`` on Windows writes a ``.pyd`` beside extension modules.
    Those files are not source edits. Tracked modifications are still reported.
    """
    kept: list[str] = []
    for line in porcelain.splitlines():
        if line.startswith("??"):
            path = line[3:].strip().strip('"').replace("\\", "/")
            if _UNTRACKED_BUILD_ARTIFACT.search(path):
                continue
        if line.strip():
            kept.append(line)
    return "\n".join(kept)


class GitWorkspaceError(RuntimeError):
    """Raised when Git ingestion, pinning, or cleanliness verification fails."""


def resolve_workspace_repo(workspaces_root: Path, repository_url: str | None = None) -> Path:
    """Locate the pinned checkout that matches a task's repository URL.

    Unit fixtures and the Click baseline live at ``workspaces/click``. An unseen
    compatible repository is used when its URL basename matches a sibling checkout.
    """
    root = workspaces_root.resolve()
    cleaned_url = (repository_url or "").strip().rstrip("/")
    if cleaned_url:
        name = cleaned_url.removesuffix(".git").split("/")[-1]
        if name:
            named = root / name
            if named.is_dir():
                return named
    click = root / "click"
    url_is_click = cleaned_url.endswith("/click")
    if click.is_dir() and (not cleaned_url or url_is_click):
        return click
    if root.is_dir():
        git_repos = [
            child
            for child in sorted(root.iterdir())
            if child.is_dir()
            and not child.name.startswith(".")
            and (child / ".git").exists()
        ]
        if len(git_repos) == 1:
            return git_repos[0]
    if click.is_dir():
        return click
    raise FileNotFoundError(
        f"Pinned upstream workspace not found under {root}"
        + (f" for {repository_url}" if repository_url else "")
    )


def scoped_safe_directory_args(
    repo_dir: Path, *, trusted_root: Path | None = None
) -> list[str]:
    """Return narrowly scoped ``-c safe.directory=<path>`` flags for one verified repo path."""
    resolved = (
        ensure_within_root(trusted_root, repo_dir)
        if trusted_root is not None
        else repo_dir.resolve()
    )
    return ["-c", f"safe.directory={resolved.as_posix()}"]


def _run_git(
    args: list[str],
    *,
    cwd: Path | None = None,
    safe_repo_dir: Path | None = None,
) -> str:
    safe_dir = safe_repo_dir or cwd
    safe_flags = scoped_safe_directory_args(safe_dir) if safe_dir is not None else []
    proc = run_hidden(["git", *safe_flags, *args], cwd=cwd)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise GitWorkspaceError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout.strip()


def _normalize_repo_url(url: str) -> str:
    return url.strip().rstrip("/").removesuffix(".git")


def _detect_license(repo_dir: Path) -> str:
    pyproject = repo_dir / "pyproject.toml"
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        lic = data.get("project", {}).get("license")
        if isinstance(lic, str) and lic.strip():
            return lic.strip()
        if isinstance(lic, dict) and isinstance(lic.get("text"), str):
            return str(lic["text"]).strip()
    for name in ("LICENSE", "LICENSE.txt", "LICENSE.md"):
        candidate = repo_dir / name
        if candidate.is_file():
            first_line = candidate.read_text(encoding="utf-8", errors="ignore").splitlines()[0:1]
            if first_line and first_line[0].strip():
                return first_line[0].strip()
            return name
    return "UNKNOWN"


def _detect_python_requires(repo_dir: Path) -> str:
    pyproject = repo_dir / "pyproject.toml"
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        req = data.get("project", {}).get("requires-python")
        if isinstance(req, str) and req.strip():
            return req.strip()
    return "UNKNOWN"


class GitWorkspaceManager:
    """Manages pinned pristine checkouts and isolated worktrees within a trusted root."""

    def __init__(self, workspaces_root: Path) -> None:
        self.workspaces_root = workspaces_root.resolve()
        self.workspaces_root.mkdir(parents=True, exist_ok=True)

    def resolve_workspace_path(self, workspace_dir: Path) -> Path:
        """Resolve a workspace path safely inside self.workspaces_root."""
        if (
            not workspace_dir.is_absolute()
            and workspace_dir.parts[:1] == (self.workspaces_root.name,)
        ):
            candidate = (self.workspaces_root.parent / workspace_dir).resolve()
            return ensure_within_root(self.workspaces_root, candidate)
        return ensure_within_root(self.workspaces_root, workspace_dir)

    def ensure_pinned_clone(
        self,
        *,
        upstream_url: str,
        base_commit: str,
        workspace_dir: Path,
        allow_dirty: bool = False,
        allow_unapproved: bool = False,
    ) -> RepositorySnapshot:
        """Ensure workspace_dir holds an exact, clean checkout of upstream_url@base_commit."""
        normalized_url = _normalize_repo_url(upstream_url)
        if not allow_unapproved and normalized_url not in APPROVED_UPSTREAM_REPOS:
            raise GitWorkspaceError(f"Repository {upstream_url!r} is not in approved list.")
        commit = base_commit.strip().lower()
        if not _SHA40_RE.match(commit):
            raise GitWorkspaceError(f"base_commit must be a 40-char hex SHA, got {base_commit!r}")

        target_dir = self.resolve_workspace_path(workspace_dir)

        if not (target_dir / ".git").exists():
            target_dir.parent.mkdir(parents=True, exist_ok=True)
            _run_git(["clone", normalized_url, str(target_dir)])
        else:
            origin = _normalize_repo_url(_run_git(["remote", "get-url", "origin"], cwd=target_dir))
            if origin != normalized_url:
                raise GitWorkspaceError(
                    f"Workspace {target_dir} remote {origin!r} does not match {normalized_url!r}"
                )

        if not allow_dirty:
            dirty = _run_git(["status", "--porcelain"], cwd=target_dir)
            if dirty and os.name != "nt":
                # Cross-OS container bind mounts from Windows checkouts report CRLF/filemode noise.
                dirty = _run_git(
                    [
                        "-c",
                        "core.filemode=false",
                        "-c",
                        "core.autocrlf=true",
                        "status",
                        "--porcelain",
                    ],
                    cwd=target_dir,
                )
            dirty = meaningful_status(dirty)
            if dirty:
                raise GitWorkspaceError(
                    f"Workspace {target_dir} is dirty; refusing to mutate:\n{dirty}"
                )

        current_head = _run_git(["rev-parse", "HEAD"], cwd=target_dir).lower()
        if current_head != commit:
            # Fetch only if commit object is not present locally.
            has_commit = run_hidden(
                [
                    "git",
                    *scoped_safe_directory_args(target_dir, trusted_root=self.workspaces_root),
                    "cat-file",
                    "-e",
                    f"{commit}^{{commit}}",
                ],
                cwd=target_dir,
            )
            if has_commit.returncode != 0:
                _run_git(["fetch", "--tags", "origin"], cwd=target_dir)
            _run_git(["checkout", "--detach", commit], cwd=target_dir)

        verified_head = _run_git(["rev-parse", "HEAD"], cwd=target_dir).lower()
        if verified_head != commit:
            raise GitWorkspaceError(
                f"Commit pinning mismatch: expected {commit}, got {verified_head}"
            )
        tree_hash = _run_git(["rev-parse", "HEAD^{tree}"], cwd=target_dir).lower()

        return RepositorySnapshot(
            upstream_url=normalized_url,
            base_commit=verified_head,
            tree_hash=tree_hash,
            license_name=_detect_license(target_dir),
            python_requires=_detect_python_requires(target_dir),
            baseline_passed=False,
            baseline_summary="not executed during static inspection",
        )

    def create_isolated_worktree(
        self,
        *,
        base_repo_dir: Path,
        worktree_dir: Path,
        base_commit: str,
    ) -> Path:
        """Create an isolated detached worktree from a pinned repository."""
        repo_path = self.resolve_workspace_path(base_repo_dir)
        target_path = self.resolve_workspace_path(worktree_dir)
        if target_path.exists():
            raise GitWorkspaceError(f"Worktree target already exists: {target_path}")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        _run_git(
            ["worktree", "add", "--detach", str(target_path), base_commit],
            cwd=repo_path,
        )
        return target_path

    def remove_isolated_worktree(self, *, base_repo_dir: Path, worktree_dir: Path) -> None:
        """Remove an isolated worktree without affecting the base checkout."""
        repo_path = self.resolve_workspace_path(base_repo_dir)
        target_path = self.resolve_workspace_path(worktree_dir)
        if target_path.exists():
            _run_git(["worktree", "remove", "--force", str(target_path)], cwd=repo_path)
