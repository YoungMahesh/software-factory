"""Self-validation of the Launch Option table (ADR 0148 decision 3): a bad entry fails when the module loads."""

from __future__ import annotations

from collections.abc import Sequence

from ._hooks import HOOKS
from ._option import LaunchOption


def _unique(label: str, values: Sequence) -> None:
    seen: set = set()
    for value in values:
        if value in seen:
            raise ValueError(f"launch options: duplicate {label} {value!r}")
        seen.add(value)


def validate_options(options: Sequence[LaunchOption]) -> None:
    """Raises ValueError when names, flags or ranks repeat, or a referenced option or hook does not exist."""
    names = {option.name for option in options}
    _unique("name", [option.name for option in options])
    _unique("flag", [flag for option in options for flag in option.flags])
    _unique("match_rank", [option.match_rank for option in options if option.matched])
    _unique("tunnel rank", [option.tunnel.rank for option in options if option.tunnel])
    for option in options:
        if option.kind not in ("switch", "value"):
            raise ValueError(f"launch option {option.name!r}: kind must be 'switch' or 'value'")
        if not all(flag.startswith("--") for flag in option.flags):
            raise ValueError(f"launch option {option.name!r}: flags must start with '--'")
        if option.flag != "--" + option.name.replace("_", "-"):
            raise ValueError(f"launch option {option.name!r}: flag {option.flag!r} does not match its name")
        if not option.help or not option.doc:
            raise ValueError(f"launch option {option.name!r}: help text and doc are required")
        references = [
            *option.requires, *option.conflicts, *option.implies,
            *(var.option for var in option.env if var.option), *([option.tunnel.option] if option.tunnel else []),
        ]
        for reference in references:
            if reference not in names:
                raise ValueError(f"launch option {option.name!r} refers to unknown option {reference!r}")
        for var in option.env:
            if (var.value is None) == (var.option is None):
                raise ValueError(f"launch option {option.name!r}: env {var.name} needs a value or an option, not both")
        if option.hook is not None and option.hook not in HOOKS:
            raise ValueError(f"launch option {option.name!r} names unknown hook {option.hook!r}")
        if option.requires_error and not option.requires:
            raise ValueError(f"launch option {option.name!r}: requires_error without requires")
