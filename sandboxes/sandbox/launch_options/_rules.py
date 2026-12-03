"""What the Launch Option table says about a set of values: which options are on, and which combinations are errors."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._table import LAUNCH_OPTIONS


def active_options(values: Mapping[str, Any]) -> frozenset[str]:
    """The options that are on: those with a truthy value, plus everything they imply."""
    by_name = {option.name: option for option in LAUNCH_OPTIONS}
    active = {name for name in by_name if values.get(name)}
    pending = list(active)
    while pending:
        for implied in by_name[pending.pop()].implies:
            if implied not in active:
                active.add(implied)
                pending.append(implied)
    return frozenset(active)


def option_error(values: Mapping[str, Any], *, command_line: bool = False) -> str | None:
    """The first error in a combination of options, or None.

    An option that differs from its default needs every option it ``requires``, and two that ``conflict``
    cannot both differ. On the command line an option with its own ``requires_error`` is left to the launch
    request's check, which raises that message.
    """
    by_name = {option.name: option for option in LAUNCH_OPTIONS}
    active = active_options(values)

    def is_set(name: str) -> bool:
        return values.get(name, by_name[name].default) != by_name[name].default

    for option in LAUNCH_OPTIONS:
        if not is_set(option.name) or (command_line and option.requires_error):
            continue
        for needed in option.requires:
            if needed not in active:
                return option.requires_error or f"{option.flag} can only be used with {by_name[needed].flag}."
    for option in LAUNCH_OPTIONS:
        for other in option.conflicts:
            if is_set(option.name) and is_set(other):
                return f"{option.flag} and {by_name[other].flag} cannot be used together."
    return None
