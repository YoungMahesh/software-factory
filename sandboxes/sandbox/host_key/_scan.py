"""Fetch a host's public SSH keys without trusting them. Nothing here writes anything."""

from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess
from typing import Callable

from ._known_hosts import SCAN_TYPES, fingerprint, valid_key

_HOST = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")


class ScanError(RuntimeError):
    """The host keys could not be fetched; the message says why."""


@dataclass(frozen=True)
class ScannedKey:
    key_type: str
    key: str  # base64 public key blob (public, not a secret)

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.key)


def parse_scan(stdout: str) -> list[ScannedKey]:
    """Keys from ``ssh-keyscan`` output. Lines that are not a valid public key are dropped; duplicates collapse."""
    found: dict[tuple[str, str], ScannedKey] = {}
    for raw in stdout.splitlines():
        parts = raw.strip().split()
        if len(parts) >= 3 and not parts[0].startswith("#") and valid_key(parts[1], parts[2]):
            found.setdefault((parts[1], parts[2]), ScannedKey(parts[1], parts[2]))
    return list(found.values())


def scan_host_keys(
    host: str, port: int, timeout: int = 10, *, run: Callable[..., subprocess.CompletedProcess] | None = None,
) -> list[ScannedKey]:
    """``ssh-keyscan`` the host (ed25519, ecdsa, rsa). The result is untrusted until the operator confirms it."""
    if not _HOST.match(host):
        raise ScanError(f"The host name {host!r} is not a valid SSH host.")
    cmd = ["ssh-keyscan", "-p", str(port), "-T", str(timeout), "-t", SCAN_TYPES, host]
    try:
        res = (run or subprocess.run)(cmd, timeout=timeout + 10, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise ScanError("ssh-keyscan is not installed on this machine (it ships with the OpenSSH client).") from None
    except subprocess.TimeoutExpired:
        raise ScanError(f"No answer from {host}:{port} within {timeout}s.") from None
    except OSError as exc:
        raise ScanError(f"Cannot run ssh-keyscan: {type(exc).__name__}") from None
    keys = parse_scan(res.stdout or "")
    if not keys:
        raise ScanError(f"{host}:{port} returned no SSH host keys. Check the host, the port and that sshd is running.")
    return keys
