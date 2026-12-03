"""The launcher's interpreter: turns the active Launch Options into environment variables, tunnel ports and volumes."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ._hooks import HOOKS
from ._rules import active_options
from ._table import LAUNCH_OPTIONS


@dataclass
class LaunchEffects:
    """What the active options do to a sandbox launch."""

    active: frozenset[str]
    env: dict[str, str] = field(default_factory=dict)
    encrypted_ports: list[int] = field(default_factory=list)
    volumes: dict[str, Any] = field(default_factory=dict)
    memory_gb: int | None = None
    t3_persist: bool = False


def apply_launch_options(values: Mapping[str, Any]) -> LaunchEffects:
    """Computes the effects of ``values`` (option name to value, every option present)."""
    effects = LaunchEffects(active=active_options(values))
    ports: list[tuple[int, int]] = []
    for option in LAUNCH_OPTIONS:
        if option.name not in effects.active:
            continue
        for var in option.env:
            value = var.value if var.option is None else values[var.option]
            if value:
                effects.env[var.name] = str(value)
        if option.tunnel and values[option.tunnel.option] != option.tunnel.skip_port:
            ports.append((option.tunnel.rank, values[option.tunnel.option]))
        if option.hook:
            HOOKS[option.hook](values, effects)
    effects.encrypted_ports = [port for _, port in sorted(ports)]
    effects.volumes = dict(sorted(effects.volumes.items()))  # by mount path: the Gradle volumes, then T3 Code's
    return effects
