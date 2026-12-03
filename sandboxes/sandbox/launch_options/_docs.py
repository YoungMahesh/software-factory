"""The launch-option table of ``docs/guides/cli.md``, rendered from the registry (a Generated Block)."""

from __future__ import annotations

from ._table import LAUNCH_OPTIONS


def render_launch_options_table() -> str:
    """Markdown table of each Launch Option's flag, type, default and reference wording."""
    rows = ["| Flag | Type | Default | Description |", "| :--- | :--- | :--- | :--- |"]
    for option in LAUNCH_OPTIONS:
        default = option.doc_default or f"`{option.default}`"
        rows.append(f"| `{option.flag}` | {option.doc_type} | {default} | {option.doc.replace('|', chr(92) + '|')} |")
    return "\n".join(rows)
