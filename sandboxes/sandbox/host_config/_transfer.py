"""Bulk access to the non-secret ``host_settings`` record for Settings Export and import (ADR 0132).

Only the settings record is touched here: a credential is stored in a different record, so an export or an
import cannot read or write one even through a mistake in the caller.
"""

from . import _state
from ._registry import Key
from ._service import HostConfig


def exportable_keys(config: HostConfig) -> tuple[Key, ...]:
    """Every non-secret key the registry marks exportable, so keys added by later slices are included."""
    return tuple(key for key in config.registry.settings() if key.exportable)


def stored_settings(config: HostConfig) -> dict[str, str]:
    """Exportable settings that hold a stored value (saved or imported); defaults are not stored values."""
    stored: dict[str, str] = {}
    for key in exportable_keys(config):
        entry = _state.read(config.store, key, config._environ)
        if entry is not None:
            stored[key.name] = entry.value
    return stored


def replace_settings(config: HostConfig, values: dict[str, str], dropped: set[str]) -> None:
    """Set ``values`` and remove ``dropped`` in one transaction; every touched key counts as decided for seeding."""
    keys = {key.name: key for key in exportable_keys(config)}
    unknown = (set(values) | dropped) - set(keys)
    if unknown:
        raise KeyError("not an exportable setting")

    def transition(record: _state.Record) -> None:
        for name in sorted(set(values) | dropped):
            if name not in record.seeded:
                record.seeded.append(name)
            if name in values:
                record.entries[name] = _state.Entry(value=keys[name].validate(values[name]))
            else:
                record.entries.pop(name, None)

    _state.modify(config.store, _state.SETTINGS_RECORD, transition)
