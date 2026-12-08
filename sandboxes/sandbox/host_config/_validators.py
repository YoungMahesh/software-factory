"""Validators for registered keys: each returns the normalized value or raises ``Rejected`` with fixed text."""

import base64
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ._errors import Rejected

MAX_VALUE_LENGTH = 8192

_EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
_TIMEZONE = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+)*$")
_DOMAIN = re.compile(r"^(https?://)?([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*(:\d{1,5})?$")
_VOLUME_PREFIX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_GITHUB_ORG = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_SSH_KEY_TYPES = frozenset({
    "ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521",
    "sk-ssh-ed25519@openssh.com", "sk-ecdsa-sha2-nistp256@openssh.com",
})


def _single_line(value: str, label: str, limit: int) -> str:
    value = value.strip()
    if not value:
        raise Rejected(f"Enter {label}.")
    if len(value) > limit:
        raise Rejected(f"{label[0].upper()}{label[1:]} must be at most {limit} characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise Rejected(f"{label[0].upper()}{label[1:]} must be a single line of printable characters.")
    return value


def text(value: str) -> str:
    """Any single-line value; used for credentials whose format is checked by a verify hook instead."""
    return _single_line(value, "a value", MAX_VALUE_LENGTH)


def person_name(value: str) -> str:
    return _single_line(value, "a name", 200)


def email(value: str) -> str:
    value = _single_line(value, "an email address", 254)
    if not _EMAIL.match(value):
        raise Rejected("Enter an email address such as name@example.com.")
    return value


def timezone(value: str) -> str:
    value = _single_line(value, "a timezone", 64)
    # The pattern keeps ZoneInfo from resolving anything other than an IANA key (no paths, no dots).
    if not _TIMEZONE.match(value):
        raise Rejected("Enter an IANA timezone such as Europe/Berlin.")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise Rejected("Enter an IANA timezone such as Europe/Berlin.") from None
    return value


def domain(value: str) -> str:
    value = _single_line(value, "a domain", 253)
    if not _DOMAIN.match(value):
        raise Rejected("Enter a domain such as sandboxes.example.com, optionally with http:// or https://.")
    return value


def volume_prefix(value: str) -> str:
    """A Sign-in Pool prefix: the volumes are ``<prefix>-a``, ``-b``, ``-c`` and a Modal name is at most 64 characters."""
    value = _single_line(value, "a prefix", 61)
    if not _VOLUME_PREFIX.match(value):
        raise Rejected("Use letters, digits, dots, dashes, and underscores only.")
    return value


def ssh_public_key(value: str) -> str:
    """One OpenSSH public key line whose encoded blob names the same key type as its prefix."""
    value = _single_line(value, "an SSH public key", 4096)
    parts = value.split(None, 2)
    message = "Enter one OpenSSH public key line such as ssh-ed25519 AAAA… comment."
    if len(parts) < 2 or parts[0] not in _SSH_KEY_TYPES:
        raise Rejected(message)
    try:
        blob = base64.b64decode(parts[1], validate=True)
    except ValueError:
        raise Rejected(message) from None
    prefix = parts[0].encode()
    # The blob starts with a length-prefixed copy of the key type; a mismatch means a corrupted or foreign line.
    if len(blob) < 4 + len(prefix) or blob[:4] != len(prefix).to_bytes(4, "big") or blob[4:4 + len(prefix)] != prefix:
        raise Rejected(message)
    return value


def github_org(value: str) -> str:
    """A GitHub user or organization login: letters, digits, and single hyphens inside, at most 39 characters."""
    value = _single_line(value, "a GitHub organization", 39)
    if not _GITHUB_ORG.match(value):
        raise Rejected("Enter a GitHub organization or user name such as acme: letters, digits, and hyphens only.")
    return value


def github_token(value: str) -> str:
    """One token with no whitespace; GitHub itself decides whether it is valid."""
    value = _single_line(value, "a GitHub token", 255)
    if any(char.isspace() for char in value):
        raise Rejected("A GitHub token has no spaces. Paste only the token.")
    return value


def api_key(value: str) -> str:
    """One printable ASCII token, so a key can be sent as an HTTP header value."""
    value = _single_line(value, "an API key", 512)
    if not value.isascii() or any(char.isspace() for char in value):
        raise Rejected("An API key has no spaces. Paste only the key.")
    return value
