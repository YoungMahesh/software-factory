"""What the Launch Option table says about a set of values: which options are on, and which combinations are errors."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ._option import LaunchOption
from ._table import LAUNCH_OPTIONS, UNCONDITIONAL_EFFECTS

_BY_NAME = {option.name: option for option in LAUNCH_OPTIONS}


def is_set(option: LaunchOption, values: Mapping[str, Any]) -> bool:
    """Whether a value turns the option on: a switch or an option with no default needs a truthy value
    and an option with a default must differ from it."""
    value = values.get(option.name, option.default)
    if option.default is None or option.default is False:
        return bool(value)
    return value != option.default


def active_options(values: Mapping[str, Any]) -> frozenset[str]:
    """The options that are on (set), plus everything they imply."""
    active = {option.name for option in LAUNCH_OPTIONS if is_set(option, values)}
    pending = list(active)
    while pending:
        for implied in _BY_NAME[pending.pop()].implies:
            if implied not in active:
                active.add(implied)
                pending.append(implied)
    return frozenset(active)


def image_layers(names: Iterable[str]) -> frozenset[str]:
    """The optional image layers that the named options enable, with those of the options they imply."""
    active = active_options({name: True for name in names})
    return frozenset(
        [layer for option in LAUNCH_OPTIONS if option.name in active for layer in option.image_layers]
        + [layer for effect in UNCONDITIONAL_EFFECTS for layer in effect.image_layers]
    )


def option_error(values: Mapping[str, Any], *, command_line: bool = False) -> str | None:
    """The first error in a combination of options, or None.

    A set option needs every option it ``requires``, and two that ``conflict`` cannot both be set. Errors are
    reported by ``check_rank`` then table order. On the command line an option with its own ``requires_error``
    is left to the launch request's check, which raises that message.
    """
    active = active_options(values)
    ordered = sorted(LAUNCH_OPTIONS, key=lambda option: option.check_rank)
    for option in ordered:
        if not is_set(option, values) or (command_line and option.requires_error):
            continue
        for needed in option.requires:
            if needed not in active:
                return option.requires_error or f"{option.flag} can only be used with {_BY_NAME[needed].flag}."
    for option in ordered:
        for other in option.conflicts:
            if is_set(option, values) and is_set(_BY_NAME[other], values):
                return f"{option.flag} and {_BY_NAME[other].flag} cannot be used together."
    return None
