"""Atomic sign-in transitions and the one-time import of the legacy environment key."""

import os

from ._models import SignIn, State, now_iso

KEY = "opencode_sign_in"


def _import_env() -> State:
    # No network call here: the imported key stays "unchecked" until someone re-checks it.
    key = os.environ.get("OPENCODE_GO_API_KEY", "").strip()
    return State(initialized=True, sign_in=SignIn(key=key, imported=True, updated_at=now_iso()) if key else None)


def modify(store, transition):
    with store._tx() as conn:
        for suffix in ("", "-wal", "-shm"):
            path = store.db_path.with_name(store.db_path.name + suffix)
            if path.exists():
                path.chmod(0o600)
        current = store._db_get_singleton(conn, KEY, State)
        state = current.model_copy(deep=True) if current else _import_env()
        result = transition(state)
        if state != current:
            store._db_put_singleton(conn, KEY, state)
        return result


def read(store) -> State:
    # Initialization is a durable transition; subsequent status reads are write-free.
    with store._tx(read_only=True) as conn:
        state = store._db_get_singleton(conn, KEY, State)
    if state is None:
        return modify(store, lambda state: state.model_copy(deep=True))
    return state
