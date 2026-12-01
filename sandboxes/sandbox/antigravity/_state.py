"""Atomic account transitions and one-time legacy environment import."""

import json
import os
import re
import uuid

from shared.antigravity_client import ANTIGRAVITY_CLIENT_ID, ANTIGRAVITY_CLIENT_SECRET

from ._models import Account, Credentials, State, now

KEY = "antigravity_accounts"


def oauth_client() -> tuple[str, str]:
    """The pinned Antigravity CLI's published OAuth client; no operator input (ADR 0130, decision 10)."""
    return ANTIGRAVITY_CLIENT_ID, ANTIGRAVITY_CLIENT_SECRET


def slug(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "-", name.lower().strip()).strip("-") or "account"


def _import_legacy() -> State:
    try:
        entries = json.loads(os.environ.get("ANTIGRAVITY_TOKENS", "[]"))
        if not isinstance(entries, list):
            raise ValueError
        state = State(initialized=True)
        client_id, secret = oauth_client()
        for index, entry in enumerate(entries):
            if isinstance(entry, str):
                name, token = f"Account {index + 1}", entry
            elif isinstance(entry, dict):
                name = entry.get("name") or f"Account {index + 1}"
                token = entry.get("token") or entry.get("refresh_token")
            else:
                raise ValueError
            if not isinstance(name, str) or not isinstance(token, str) or not token:
                raise ValueError
            instance = "antigravity" if index == 0 else f"antigravity-{slug(name)}"
            if instance in state.used_instances or any(a.name == name for a in state.accounts):
                raise ValueError
            state.accounts.append(Account(
                id=uuid.uuid4().hex, name=name, instance_id=instance, quota_key=name, imported=True,
                credentials=Credentials(refresh_token=token, client_id=client_id, client_secret=secret),
            ))
            state.used_instances.append(instance)
        return state
    except (ValueError, TypeError):
        raise ValueError("Cannot import ANTIGRAVITY_TOKENS: expected uniquely named accounts with distinct provider IDs and refresh tokens.") from None


def modify(store, transition):
    with store._tx() as conn:
        for suffix in ("", "-wal", "-shm"):
            path = store.db_path.with_name(store.db_path.name + suffix)
            if path.exists():
                path.chmod(0o600)
        current = store._db_get_singleton(conn, KEY, State)
        state = current.model_copy(deep=True) if current else _import_legacy()
        for row in state.accounts:
            if row.attempt and row.attempt.active and row.attempt.expires_at <= now():
                row.attempt.status = "expired"
        result = transition(state)
        if state != current:
            store._db_put_singleton(conn, KEY, state)
        return result


def read(store) -> State:
    # Initialization and expiry are durable transitions; subsequent status reads are write-free.
    with store._tx(read_only=True) as conn:
        state = store._db_get_singleton(conn, KEY, State)
    if state is None or any(a.attempt and a.attempt.active and a.attempt.expires_at <= now() for a in state.accounts):
        return modify(store, lambda state: state.model_copy(deep=True))
    return state


def account(state: State, account_id: str) -> Account:
    row = next((a for a in state.accounts if a.id == account_id), None)
    if row is None:
        raise KeyError("Antigravity account not found")
    return row
