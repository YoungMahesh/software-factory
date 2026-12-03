"""The Launch Option table of ``docs/guides/cli.md``, rendered from the registry (a Generated Block)."""

from __future__ import annotations

from ._table import LAUNCH_OPTIONS


def render_launch_options_table() -> str:
    """Markdown table of each Launch Option's flags, default and help text."""
    rows = ["| Flag | Default | Description |", "| :--- | :--- | :--- |"]
    for option in LAUNCH_OPTIONS:
        flags = ", ".join(f"`{flag}`" for flag in option.flags)
        rows.append(f"| {flags} | `{option.default}` | {option.help.replace('|', chr(92) + '|')} |")
    return "\n".join(rows)
