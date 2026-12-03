"""The pinned key in the Central Config Store: where it is, and how to reach the store. Public keys only."""

from __future__ import annotations

from pathlib import Path

from sandbox.config import parse_env_file, resolve_factory_root
from sandbox.config_store import CentralConfigStore
from sandbox.env_store import resolve_gh_org, resolve_gh_token

# Beside env/, caddy/ and scratchpad/ (ADR 0093). One file; each line names its host, so several hosts can share it.
STORE_PATH = "factory-host/known_hosts"


class StoreNotConfigured(RuntimeError):
    """The Central Config Store cannot be opened because its owner or token is missing."""


def open_store() -> CentralConfigStore:
    """The store, from the same settings the other factory commands use (process environment, factory-root .env, host)."""
    root: Path = resolve_factory_root()
    dotenv = parse_env_file(root / ".env") if (root / ".env").is_file() else {}
    owner = resolve_gh_org(extra=dotenv)
    token = resolve_gh_token(extra=dotenv)
    if not owner or not token:
        missing = " and ".join(name for name, value in (("GH_TOKEN", token), ("GH_ORG_NAME", owner)) if not value)
        raise StoreNotConfigured(
            f"the Central Config Store needs {missing}, which is not set. Set GH_TOKEN and GH_ORG_NAME in the "
            "environment or the factory-root .env (GH_TOKEN can also come from `gh auth login`)"
        )
    return CentralConfigStore(owner, token)


def read_text(store: CentralConfigStore) -> str | None:
    """The stored file, or ``None`` when nothing was ever pinned."""
    stored = store.read(STORE_PATH)
    return None if stored is None else stored.content.decode("utf-8", errors="replace")


def write_text(store: CentralConfigStore, text: str, message: str) -> None:
    """Conditional write: a concurrent change makes it fail instead of overwriting."""
    store.upsert(STORE_PATH, text.encode("utf-8"), message)
