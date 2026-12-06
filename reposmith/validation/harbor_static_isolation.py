"""Run Harbor no-network tasks when the Docker kernel lacks nftables fib.

Harbor 0.25 prefers an nftables sidecar (``CONFIG_NFT_FIB_INET``) for dynamic
network policy. Docker Desktop's kernel often omits that option, so the
sidecar cannot start and Harbor refuses ``network_mode = "no-network"``.

Harbor already ships ``docker-compose-no-network.yaml``, which sets Compose
``network_mode: none``. That removes the container's network stack. It is
stricter than a deny-all firewall and is the static isolation the other
Harbor environments use. This module selects that file only when every phase
is ``no-network`` and the sidecar cannot load. Allowlists still require the
sidecar and are not weakened.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

_INSTALLED = False
_LAUNCH = (
    "import reposmith.validation.harbor_static_isolation as iso; "
    "iso.install(); "
    "from harbor.cli.main import app; app()"
)


def policies_use_only_no_network(modes: Sequence[str]) -> bool:
    """True when every phase is static no-network and at least one phase exists."""
    return bool(modes) and all(mode == "no-network" for mode in modes)


def harbor_cli_command(harbor_exe: str, args: Sequence[str]) -> list[str]:
    """Launch Harbor with the static no-network fallback installed first.

    ``sys.executable`` is left untouched so unit tests can pass a fake interpreter.
    """
    if Path(harbor_exe) == Path(sys.executable):
        return [harbor_exe, *args]
    return [sys.executable, "-c", _LAUNCH, *args]


def install() -> None:
    """Patch Harbor's Docker environment once per process."""
    global _INSTALLED
    if _INSTALLED:
        return

    from harbor.environments.docker import COMPOSE_NO_NETWORK_PATH
    from harbor.environments.docker.docker import DockerEnvironment
    from harbor.models.task.config import NetworkMode

    original_capabilities = DockerEnvironment.capabilities.fget
    original_paths = DockerEnvironment._docker_compose_paths.fget
    original_apply = DockerEnvironment._apply_network_policy

    def _static_none(env: DockerEnvironment) -> bool:
        if getattr(env, "_enable_egress_control", True):
            return False
        policy = getattr(env, "_network_policy", None)
        if policy is None:
            return False
        phases = list(getattr(env, "_phase_network_policies", []) or [])
        modes = [policy.network_mode.value, *(item.network_mode.value for item in phases)]
        return policies_use_only_no_network(modes)

    def capabilities(self: DockerEnvironment):
        caps = original_capabilities(self)
        if _static_none(self):
            return caps.model_copy(
                update={"disable_internet": True, "dynamic_network_policy": False}
            )
        return caps

    def compose_paths(self: DockerEnvironment):
        paths = list(original_paths(self))
        if _static_none(self) and COMPOSE_NO_NETWORK_PATH not in paths:
            paths.append(COMPOSE_NO_NETWORK_PATH)
        return paths

    async def apply_policy(self: DockerEnvironment, network_policy):
        if _static_none(self) and network_policy.network_mode == NetworkMode.NO_NETWORK:
            return None
        return await original_apply(self, network_policy)

    DockerEnvironment.capabilities = property(capabilities)  # type: ignore[method-assign]
    DockerEnvironment._docker_compose_paths = property(compose_paths)  # type: ignore[method-assign]
    DockerEnvironment._apply_network_policy = apply_policy  # type: ignore[method-assign]
    _INSTALLED = True
