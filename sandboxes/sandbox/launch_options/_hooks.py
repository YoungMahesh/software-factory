"""Named effects of Launch Options that a table cannot express (ADR 0150 decision 3).

Each hook runs when the option that names it is active, after that option's plain environment and tunnel.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from shared.image import T3_STORAGE_MOUNT_PATH, get_gradle_volumes, get_t3_usage_volumes

if TYPE_CHECKING:
    from ._effects import LaunchEffects


def vm_swap(values: Mapping[str, Any], effects: LaunchEffects) -> None:
    """A VM sizes its swapfile at twice the deprecated ``--memory`` (2 GB when none is given)."""
    memory_gb = values["memory"]
    effects.memory_gb = memory_gb
    effects.env["SWAP_GB"] = str(memory_gb * 2 if memory_gb else 2)


def t3_persistence(values: Mapping[str, Any], effects: LaunchEffects) -> None:
    """T3 Code usage persistence is derived: on with ``--t3`` unless ``--no-t3-persist``; it needs the usage volume."""
    if values["no_t3_persist"]:
        return
    effects.t3_persist = True
    effects.env["ENABLE_T3_PERSISTENCE"] = "1"
    effects.env["T3_USAGE_VOLUME"] = values["t3_usage_volume"]
    effects.env["ANTIGRAVITY_DATA_DIR"] = f"{T3_STORAGE_MOUNT_PATH}/conversations"
    effects.volumes.update(get_t3_usage_volumes(name=values["t3_usage_volume"]))


def gradle_volumes(values: Mapping[str, Any], effects: LaunchEffects) -> None:
    """React Native keeps its Gradle caches on Modal Volumes."""
    effects.volumes.update(get_gradle_volumes())


HOOKS: dict[str, Callable[[Mapping[str, Any], LaunchEffects], None]] = {
    "vm_swap": vm_swap,
    "t3_persistence": t3_persistence,
    "gradle_volumes": gradle_volumes,
}
