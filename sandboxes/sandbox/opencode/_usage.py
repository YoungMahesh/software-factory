"""Verifies an OpenCode Go API key against the documented usage endpoint.

``fetch_usage`` is the single reusable call: a later quota reader gets the parsed body
(``{"usage": {...}}``) from it. The key travels only in the Authorization header and is
never placed in an exception message, so errors are safe to log and to return.
"""

import httpx

USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class KeyRejected(Exception):
    """OpenCode answered 401: the key is invalid."""


class SubscriptionRequired(Exception):
    """OpenCode answered 403: the key is valid but has no active Go subscription."""


class Unavailable(Exception):
    """Network failure, timeout, 5xx, or an unreadable answer: the key's validity is unknown."""


def plausible_key(key: str) -> bool:
    """A key must be usable as an HTTP header value: printable ASCII without whitespace."""
    return bool(key) and key.isascii() and key.isprintable() and not any(c.isspace() for c in key)


def fetch_usage(key: str, *, transport: httpx.BaseTransport | None = None) -> dict:
    """Return the parsed usage body for ``key``; raise KeyRejected, SubscriptionRequired, or Unavailable."""
    if not plausible_key(key):
        raise KeyRejected("The API key is not a valid header value.")
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
            response = client.get(USAGE_URL, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    except (httpx.HTTPError, OSError):
        raise Unavailable("OpenCode could not be reached.") from None
    if response.status_code == 401:
        raise KeyRejected("OpenCode rejected the API key.")
    if response.status_code == 403:
        raise SubscriptionRequired("OpenCode Go subscription required.")
    if response.status_code != 200:
        raise Unavailable(f"OpenCode answered HTTP {response.status_code}.")
    try:
        body = response.json()
    except ValueError:
        raise Unavailable("OpenCode returned an unreadable answer.") from None
    if not isinstance(body, dict) or not isinstance(body.get("usage"), dict):
        raise Unavailable("OpenCode returned an unexpected answer.")
    return body
