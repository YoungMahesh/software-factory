"""Strict conflict resolution for merging T3 scan caches by transcript path."""

from __future__ import annotations

import json
from typing import Any


class MergeConflict(ValueError):
    """Strict merging found divergent histories for the same transcript path."""


def entry_row_set(entry: Any) -> set[str] | None:
    """Return the canonical usage rows of a normalized cache entry, or None when unavailable."""
    if not isinstance(entry, dict):
        return None
    rows: list[Any] = []
    for field in ("r", "t"):
        value = entry.get(field, [])
        if not isinstance(value, list):
            return None
        rows.extend(value)
    return {json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows}


def resolve_candidate(path: str, normalized: list[Any]) -> int:
    """Pick the index whose rows contain every other history, or refuse the merge.

    An identical path entry is the common overlap case: two snapshots copied the same
    transcript scan. A strict superset is also safe because it carries the older rows
    plus later ones. Anything else cannot be ordered from import order alone.
    """
    if len(normalized) == 1:
        return 0
    payloads = [
        json.dumps(entry, sort_keys=True, separators=(",", ":")) for entry in normalized
    ]
    if len(set(payloads)) == 1:
        return len(normalized) - 1
    row_sets = [entry_row_set(entry) for entry in normalized]
    if any(rows is None for rows in row_sets):
        raise MergeConflict(
            f"Conflicting T3 usage history for {path!r}; refusing to choose by import order."
        )
    for index, rows in enumerate(row_sets):
        if all(rows >= other for other in row_sets if other is not None):
            return index
    raise MergeConflict(
        f"Conflicting T3 usage history for {path!r}; refusing to choose by import order."
    )


__all__ = ["MergeConflict", "entry_row_set", "resolve_candidate"]
