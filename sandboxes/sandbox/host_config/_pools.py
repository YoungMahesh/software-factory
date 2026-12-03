"""The Sign-in Pool prefix and status secret a reader uses: the Host Configuration on a host, the environment elsewhere."""

import os
from collections.abc import Mapping

from ._launch import on_factory_host
from ._pool_prefix import DEFAULT_PREFIXES
from ._registry import REGISTRY
from ._service import HostConfig

# provider -> (prefix variable, status secret variable): the first seed variable of each key. The variables are only
# an import source and the CLI's input.
VARIABLES = {
    provider: (
        REGISTRY.get(f"{provider}_pool_prefix").seed_env[0],
        REGISTRY.get(f"{provider}_status_secret").seed_env[0],
    )
    for provider in DEFAULT_PREFIXES
}


def pool_prefix(provider: str, fallback: Mapping[str, str] | None = None) -> str:
    """The Sign-in Pool prefix. On a Factory Host or Local Factory the pool is on by default (ADR 0130, decision 9).

    Elsewhere (a contributor's local CLI launch) the pool exists only when the environment names a prefix, so a launch
    with no Factory Backend to coordinate Sandbox Claims keeps its local sign-in behavior.
    """
    if on_factory_host():
        return (HostConfig().resolve(f"{provider}_pool_prefix") or "").strip()
    return ((fallback if fallback is not None else os.environ).get(VARIABLES[provider][0]) or "").strip()


def status_secret(provider: str, fallback: Mapping[str, str] | None = None) -> str:
    """The secret that signs a sandbox's pool-status token; generated on first use on a host. Never log or return it."""
    if on_factory_host():
        return HostConfig().resolve(f"{provider}_status_secret") or ""
    return ((fallback if fallback is not None else os.environ).get(VARIABLES[provider][1]) or "").strip()
