"""Static security and isolation checks for Harbor task packages."""

from __future__ import annotations

import re
from pathlib import Path

from harbor.models.task.config import NetworkMode, TaskConfig, VerifierEnvironmentMode
from pydantic import BaseModel, Field, ValidationError

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_IMAGE_RE = re.compile(r"@sha256:[0-9a-f]{64}$")
_FORBIDDEN_DOCKER_RE = re.compile(
    r"(--privileged|docker\.sock|SYS_ADMIN|GEMINI_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY)",
    re.IGNORECASE,
)
_FORBIDDEN_LEAK_COPY_RE = re.compile(
    r"^\s*(?:COPY|ADD)\b.*\b(?:tests|solution)/",
    re.IGNORECASE | re.MULTILINE,
)


class SecurityAuditResult(BaseModel):
    """Result of pre-execution security and isolation validation."""

    passed: bool
    findings: list[str] = Field(default_factory=list)


def validate_task_package_security(task_dir: Path) -> SecurityAuditResult:
    """Inspect a Harbor task package before Docker/Harbor execution; fail closed on violations."""
    root = task_dir.resolve()
    findings: list[str] = []

    if not root.is_dir():
        return SecurityAuditResult(passed=False, findings=[f"Task directory missing: {root}"])

    # 1. Symlink / traversal confinement
    for item in root.rglob("*"):
        try:
            resolved = item.resolve()
        except OSError as exc:
            findings.append(f"Unresolvable path {item}: {exc}")
            continue
        if not resolved.is_relative_to(root):
            findings.append(f"Path escapes task root: {item} -> {resolved}")

    # 2. task.toml schema, pinned commit, isolation, and resource limits
    toml_path = root / "task.toml"
    if not toml_path.is_file():
        findings.append("Missing task.toml")
    else:
        try:
            cfg = TaskConfig.model_validate_toml(toml_path.read_text(encoding="utf-8"))
        except (ValidationError, Exception) as exc:
            findings.append(f"Invalid task.toml: {exc}")
            cfg = None

        if cfg is not None:
            base_commit = str(cfg.metadata.get("base_commit", "")).lower()
            if not _SHA40_RE.match(base_commit):
                findings.append("task.toml [metadata].base_commit must be a 40-char SHA")
            if cfg.verifier.environment_mode != VerifierEnvironmentMode.SEPARATE:
                findings.append("task.toml [verifier].environment_mode must be 'separate'")
            if cfg.environment.network_mode != NetworkMode.NO_NETWORK:
                findings.append("task.toml [environment].network_mode must be 'no-network'")
            if cfg.verifier.network_mode != NetworkMode.NO_NETWORK:
                findings.append("task.toml [verifier].network_mode must be 'no-network'")
            if cfg.agent.network_mode != NetworkMode.NO_NETWORK:
                findings.append("task.toml [agent].network_mode must be 'no-network'")
            if cfg.agent.user in (None, "", "root", "0", 0):
                findings.append("task.toml [agent].user must be a non-root user")
            if not cfg.environment.cpus or not cfg.environment.memory_mb:
                findings.append("task.toml [environment] must declare cpus and memory_mb limits")

    # 3. environment/Dockerfile checks
    dockerfile = root / "environment" / "Dockerfile"
    if not dockerfile.is_file():
        findings.append("Missing environment/Dockerfile")
    else:
        df_text = dockerfile.read_text(encoding="utf-8", errors="ignore")
        from_lines = [
            line.strip()
            for line in df_text.splitlines()
            if line.strip().upper().startswith("FROM ")
        ]
        if not from_lines:
            findings.append("Dockerfile missing FROM instruction")
        for from_line in from_lines:
            image_ref = from_line.split()[1]
            if not _SHA256_IMAGE_RE.search(image_ref):
                findings.append(f"Dockerfile FROM image must pin @sha256 digest: {image_ref}")
        if _FORBIDDEN_DOCKER_RE.search(df_text):
            findings.append("Dockerfile contains forbidden privileged/socket/secret directive")
        if _FORBIDDEN_LEAK_COPY_RE.search(df_text):
            findings.append("Dockerfile references tests/ or solution/ via COPY/ADD")

    # 4. Required manifests and offline test.sh
    for rel in (
        "instruction.md",
        "solution/solve.sh",
        "solution/solution.patch",
        "tests/test.sh",
        "tests/fail_to_pass.json",
        "tests/pass_to_pass.json",
    ):
        if not (root / rel).is_file():
            findings.append(f"Missing required task entry: {rel}")

    test_sh = root / "tests" / "test.sh"
    if test_sh.is_file():
        t_text = test_sh.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"\b(curl|wget|pip\s+install|uv\s+pip\s+install)\b", t_text):
            findings.append("tests/test.sh must run offline without runtime downloads/installs")

    return SecurityAuditResult(passed=len(findings) == 0, findings=findings)
