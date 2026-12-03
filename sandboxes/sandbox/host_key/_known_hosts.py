"""The pinned ``known_hosts`` file: where it lives, how its lines look, and fingerprints. No network, no store."""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
from pathlib import Path
import tempfile

CONFIG_DIR_NAME = "software-factory"
KNOWN_HOSTS_NAME = "known_hosts"
KEY_TYPES = ("ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521", "ssh-rsa")
SCAN_TYPES = "ed25519,ecdsa,rsa"


def config_dir() -> Path:
    """``$XDG_CONFIG_HOME/software-factory``, else ``~/.config/software-factory``."""
    base = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(base).expanduser() if base else Path.home() / ".config") / CONFIG_DIR_NAME


def known_hosts_path() -> Path:
    return config_dir() / KNOWN_HOSTS_NAME


def host_pattern(host: str, port: int) -> str:
    """How known_hosts names a host: the bare name on port 22, ``[name]:port`` otherwise."""
    name = host.strip().lower()
    return name if port == 22 else f"[{name}]:{port}"


def fingerprint(key_b64: str) -> str:
    """OpenSSH's ``SHA256:`` fingerprint of a base64 public key blob."""
    digest = hashlib.sha256(base64.b64decode(key_b64)).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


def valid_key(key_type: str, key_b64: str) -> bool:
    """True when the blob decodes and its embedded type equals the declared one (rejects scan garbage)."""
    if key_type not in KEY_TYPES:
        return False
    try:
        blob = base64.b64decode(key_b64, validate=True)
    except (binascii.Error, ValueError):
        return False
    if len(blob) < 8:
        return False
    length = int.from_bytes(blob[:4], "big")
    return blob[4:4 + length] == key_type.encode("ascii")


def parse_lines(text: str) -> list[tuple[str, str, str]]:
    """``(host_field, key_type, key_b64)`` for each plain pinned-key line; comments and odd lines are skipped."""
    rows = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 3 and valid_key(parts[1], parts[2]):
            rows.append((parts[0], parts[1], parts[2]))
    return rows


def lines_for(text: str, host: str, port: int) -> list[tuple[str, str]]:
    """``(key_type, key_b64)`` pinned for exactly this host and port."""
    pattern = host_pattern(host, port)
    return [(kind, key) for field, kind, key in parse_lines(text)
            if pattern in (name.lower() for name in field.split(","))]


def pinned_ports(text: str, host: str) -> list[int]:
    """The ports that have a pinned key for this host name (22 for a bare name), sorted."""
    name = host.strip().lower()
    ports: set[int] = set()
    for field, _, _ in parse_lines(text):
        for entry in (part.lower() for part in field.split(",")):
            if entry == name:
                ports.add(22)
            elif entry.startswith(f"[{name}]:") and entry.rsplit(":", 1)[1].isdigit():
                ports.add(int(entry.rsplit(":", 1)[1]))
    return sorted(ports)


def merged_text(existing: str, host: str, port: int, keys: list[tuple[str, str]]) -> str:
    """The file with this host's lines replaced by ``keys``; other hosts' lines stay as they were."""
    pattern = host_pattern(host, port)
    kept = []
    for raw in existing.splitlines():
        parts = raw.split()
        names = [name.lower() for name in parts[0].split(",")] if parts and not parts[0].startswith("#") else []
        if pattern not in names:
            kept.append(raw.rstrip())
    kept.extend(f"{pattern} {kind} {key}" for kind, key in keys)
    return "\n".join(line for line in kept if line.strip()) + "\n"


def write_local(text: str, path: Path | None = None) -> Path:
    """Writes the file atomically with mode 0600 inside a 0700 directory."""
    target = path or known_hosts_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.parent.chmod(0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=".known_hosts-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, target)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return target


def read_local(path: Path | None = None) -> str | None:
    target = path or known_hosts_path()
    try:
        return target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def ssh_option_value(path: Path) -> str:
    """``UserKnownHostsFile`` value; quoted when the path holds whitespace."""
    text = str(path)
    return f'"{text}"' if any(ch.isspace() for ch in text) else text
