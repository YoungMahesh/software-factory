"""The secret values a public draft must never contain (ADR 0142 decision 5, ADR 0136).

Every value of MIN_SECRET_CHARS or more from every decrypted environment file of the project in the Central Config
Store (`env/<repo>/`, `staging.env` included) is a secret. A file that exists and cannot be read is reported by name,
never skipped, so the guard fails closed. Nothing here puts a value into an exception, a message or a log line: an
undecryptable file is reported by its name and the exception's type only.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import yaml

from sandbox.staging_env import Decrypt, is_staging_env_name, read_env_file_text

MIN_SECRET_CHARS = 6
_ENV_MAP = "env.map"


@dataclass
class SecretValues:
    values: dict[str, str] = field(default_factory=dict)    # secret value -> where it came from (a label, never a value)
    unreadable: dict[str, str] = field(default_factory=dict)  # file name -> why it could not be read
    files: int = 0

    def add(self, value: str, label: str) -> None:
        value = value.strip()
        if len(value) >= MIN_SECRET_CHARS:
            self.values.setdefault(value, label)


def _leaves(node: Any) -> Iterable[tuple[str, str]]:
    """Every scalar of a parsed JSON or YAML document with the key it sits under."""
    if isinstance(node, dict):
        for key, child in node.items():
            for _, value in _leaves(child):
                yield str(key), value
    elif isinstance(node, list):
        for child in node:
            yield from _leaves(child)
    elif node is not None and not isinstance(node, bool):
        yield "value", str(node)


def _values(name: str, text: str) -> Iterable[tuple[str, str]]:
    """(key, value) pairs of one decrypted file. A format that is not a plain env file is also read line by line."""
    from sandbox.env_store import parse_env_text

    pairs = list(parse_env_text(text + "\n").items())  # the newline keeps one line from being read as a path
    suffix = name.rsplit(".", 1)[-1].lower() if "." in name else "env"
    if suffix == "env":
        return pairs
    try:
        parsed = json.loads(text) if suffix == "json" else yaml.safe_load(text) if suffix in ("yaml", "yml") else None
    except (ValueError, yaml.YAMLError):
        parsed = None
    pairs.extend(_leaves(parsed))
    pairs.extend(("line", line) for line in (raw.strip() for raw in text.splitlines()) if line)
    return pairs


def load_secret_values(
    store: Any, owner: str, token: str, repo: str, *, in_sandbox: bool = False, decrypt: Decrypt | None = None,
    extra: Iterable[tuple[str, str]] = (),
) -> SecretValues:
    """Decrypt every environment file of the project and collect its values.

    Inside a sandbox `staging.env` is never decrypted (ADR 0136: Staging Credentials are not delivered to a sandbox),
    so it is reported as unreadable when it exists. `extra` are further (value, label) secrets, such as the token.
    """
    secrets = SecretValues()
    for value, label in extra:
        secrets.add(value, label)
    for entry in store.list_directory(f"env/{repo}"):
        name = str(entry.get("name", ""))
        if name == _ENV_MAP:
            continue
        if entry.get("type") != "file":
            secrets.unreadable[name or "(unnamed)"] = "it is not a file"
        elif in_sandbox and is_staging_env_name(name):
            secrets.unreadable[name] = "Staging Credentials are never read inside a sandbox"
        else:
            try:
                text = read_env_file_text(owner, token, repo, name, store=store, decrypt=decrypt)
            except Exception as exc:  # noqa: BLE001 - sops and parsers may echo content; keep only the type
                secrets.unreadable[name] = f"it could not be read or decrypted ({type(exc).__name__})"
                continue
            if text is None:
                continue
            secrets.files += 1
            try:
                for key, value in _values(name, text):
                    secrets.add(value, f"{key} in {name}")
            except Exception as exc:  # noqa: BLE001
                secrets.unreadable[name] = f"it could not be parsed ({type(exc).__name__})"
    return secrets
