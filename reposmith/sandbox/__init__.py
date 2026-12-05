"""Isolated workspace management and constrained subprocess/container execution."""

from reposmith.sandbox.docker_guard import SecurityAuditResult, validate_task_package_security
from reposmith.sandbox.git_workspace import GitWorkspaceError, GitWorkspaceManager
from reposmith.sandbox.subprocess_utils import (
    run_hidden,
    subprocess_creationflags,
    windows_safe_path,
)

__all__ = [
    "GitWorkspaceError",
    "GitWorkspaceManager",
    "SecurityAuditResult",
    "run_hidden",
    "subprocess_creationflags",
    "validate_task_package_security",
    "windows_safe_path",
]
