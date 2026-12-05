"""Official Harbor 0.25.x and Track 1 task package conventions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from harbor.models.task.config import (
    AgentConfig,
    ArtifactConfig,
    EnvironmentConfig,
    NetworkMode,
    PackageInfo,
    TaskConfig,
    TaskOS,
    VerifierConfig,
    VerifierEnvironmentMode,
)

HARBOR_SCHEMA_VERSION = "1.4"
REQUIRED_TASK_ENTRIES: tuple[str, ...] = (
    "instruction.md",
    "task.toml",
    "environment/Dockerfile",
    "solution/solve.sh",
    "solution/solution.patch",
    "tests/test.sh",
    "tests/fail_to_pass.json",
    "tests/pass_to_pass.json",
)
VERIFIER_REWARD_TEXT_CONTAINER_PATH = "/logs/verifier/reward.txt"
VERIFIER_CTRF_CONTAINER_PATH = "/logs/verifier/ctrf.json"


@dataclass(frozen=True)
class TaskTomlSpec:
    """Inputs required to build a Harbor-0.25.0-compliant and Track-1-compliant task.toml."""

    org: str
    slug: str
    description: str
    base_commit: str
    repository_url: str
    license_name: str = "BSD-3-Clause"
    difficulty: str = "medium"
    category: str = "feature_development"
    keywords: tuple[str, ...] = ("python", "click", "cli")
    agent_timeout_sec: float = 600.0
    verifier_timeout_sec: float = 300.0
    build_timeout_sec: float = 600.0
    cpus: int = 2
    memory_mb: int = 2048
    storage_mb: int = 4096
    verifier_mode: VerifierEnvironmentMode = VerifierEnvironmentMode.SEPARATE
    network_mode: NetworkMode = NetworkMode.NO_NETWORK


def build_task_config(spec: TaskTomlSpec) -> TaskConfig:
    """Construct a validated Harbor TaskConfig matching Track 1 requirements.

    Note: `base_commit` is stored in `[metadata]` so it satisfies both the official
    specification (`technical-report.pdf` p.2) and Harbor 0.25.0's strict
    `unknown-config-field` lint rule (`harbor/lint/task.py`).
    """
    metadata: dict[str, Any] = {
        "base_commit": spec.base_commit,
        "repository": spec.repository_url,
        "license": spec.license_name,
        "difficulty": spec.difficulty,
        "category": spec.category,
    }
    artifacts: list[str | ArtifactConfig] = (
        [
            ArtifactConfig(
                source="/app/src",
                exclude=["__pycache__", "*.pyc", "*.egg-info"],
            )
        ]
        if spec.verifier_mode == VerifierEnvironmentMode.SEPARATE
        else []
    )

    return TaskConfig(
        schema_version=HARBOR_SCHEMA_VERSION,
        task=PackageInfo(
            name=f"{spec.org}/{spec.slug}",
            version="1.0.0",
            description=spec.description,
            keywords=list(spec.keywords),
        ),
        metadata=metadata,
        verifier=VerifierConfig(
            timeout_sec=spec.verifier_timeout_sec,
            user="root",
            environment_mode=spec.verifier_mode,
            network_mode=spec.network_mode,
        ),
        agent=AgentConfig(
            timeout_sec=spec.agent_timeout_sec,
            user="reposmith",
            network_mode=spec.network_mode,
        ),
        environment=EnvironmentConfig(
            build_timeout_sec=spec.build_timeout_sec,
            os=TaskOS.LINUX,
            workdir="/app",
            cpus=spec.cpus,
            memory_mb=spec.memory_mb,
            storage_mb=spec.storage_mb,
            network_mode=spec.network_mode,
        ),
        artifacts=artifacts,
    )
