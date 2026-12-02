"""Hides credentials in text that comes from a command or service verify ran, before it is printed."""

from __future__ import annotations

import re
from collections.abc import Iterable

_MIN_SECRET_LENGTH = 6
_URL_USERINFO = re.compile(r"(?<=://)[^/\s@]+(?=@)")
_BEARER = re.compile(r"(?i)\b(bearer|token|basic)\s+\S+")
_GITHUB_TOKEN = re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{10,}")


def scrub(message: str, secrets: Iterable[str] = (), *, limit: int = 1500) -> str:
    """Known secrets, URL credentials, authorization values and GitHub tokens become `***`; the tail is kept."""
    for value in secrets:
        if value and len(value) >= _MIN_SECRET_LENGTH:
            message = message.replace(value, "***")
    message = _GITHUB_TOKEN.sub("***", _BEARER.sub(lambda m: f"{m.group(1)} ***", _URL_USERINFO.sub("***", message)))
    return message if len(message) <= limit else "..." + message[-limit:]
