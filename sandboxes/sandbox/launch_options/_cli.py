"""The Launch Options on the command line: parser arguments from the table, and values read back from the arguments."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from typing import Any

from ._table import LAUNCH_OPTIONS


def add_launch_arguments(
    parser: argparse.ArgumentParser,
    after: Mapping[str, Callable[[argparse.ArgumentParser], None]] | None = None,
) -> None:
    """Adds one argument per Launch Option, in table order.

    ``after`` maps an option name to a function that adds written, non-launch arguments right after it,
    so ``--help`` keeps its order.
    """
    for option in LAUNCH_OPTIONS:
        kwargs: dict[str, Any] = {"dest": option.name, "help": option.help}
        if option.kind == "switch":
            kwargs["action"] = "store_true"
        else:
            kwargs.update(default=option.default, type=option.type, metavar=option.metavar)
        parser.add_argument(*option.flags, **kwargs)
        if after and option.name in after:
            after[option.name](parser)


def launch_values(source: Any) -> dict[str, Any]:
    """Every Launch Option's value read from parsed arguments or a payload; an absent attribute is the default."""
    return {option.name: getattr(source, option.name, option.default) for option in LAUNCH_OPTIONS}
