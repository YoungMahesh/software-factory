"""GitHub Link-header pagination: one parser, used by every paged REST read."""

from __future__ import annotations

from collections.abc import Mapping


def next_link(headers: Mapping[str, str]) -> str | None:
    """Return the ``rel="next"`` target of a GitHub ``Link`` header, if there is one."""
    link = next((value for key, value in headers.items() if key.lower() == "link"), "")
    if not link:
        return None
    for part in link.split(","):
        segments = [segment.strip() for segment in part.split(";")]
        if len(segments) < 2:
            continue
        relation = next(
            (segment for segment in segments[1:] if segment.startswith("rel=")), ""
        )
        if relation.replace(" ", "") not in {'rel="next"', "rel=next"}:
            continue
        target = segments[0]
        if target.startswith("<") and target.endswith(">"):
            return target[1:-1]
    return None
