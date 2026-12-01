"""Masked hints for secret values, shared by every store that shows a credential without revealing it."""

_HINT_PREFIX = "…"
_VISIBLE = 4
# Below this length the last characters are a large part of the value, so none are shown.
_MIN_LENGTH_FOR_SUFFIX = 12


def mask_hint(value: str | None) -> str:
    """Return ``…`` plus the last four characters, never the whole of a short value."""
    if not value:
        return ""
    return _HINT_PREFIX + value[-_VISIBLE:] if len(value) >= _MIN_LENGTH_FOR_SUFFIX else _HINT_PREFIX
