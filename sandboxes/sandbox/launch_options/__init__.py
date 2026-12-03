"""Launch Options: everything a Development Sandbox can be launched with, declared once (ADR 0150).

``LAUNCH_OPTIONS`` is a table of ``LaunchOption`` entries. The command line, the launcher, the Builder's
Sandbox Features and the CLI reference are derived from it; ``LaunchRequest`` and the feature models stay
explicit classes pinned to it by agreement tests. Each option also names the optional image layers it adds
(``shared.image``).
"""

from __future__ import annotations

from ._cli import add_launch_arguments, launch_values
from ._docs import render_launch_options_table
from ._effects import LaunchEffects, apply_launch_options
from ._option import EnvVar, LaunchOption, Tunnel
from ._rules import active_options, image_layers, option_error
from ._table import LAUNCH_OPTIONS, MEMORY_ERROR
from ._validate import validate_options

__all__ = [
    "LAUNCH_OPTIONS", "MEMORY_ERROR", "EnvVar", "LaunchEffects", "LaunchOption", "Tunnel",
    "active_options", "add_launch_arguments", "apply_launch_options", "image_layers", "launch_values",
    "option_error", "render_launch_options_table", "validate_options",
]
