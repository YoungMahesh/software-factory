"""Atomic transitions for the one pending Context7 device flow."""

from ._models import State

KEY = "context7_login"


def modify(store, transition):
    with store._tx() as conn:
        for suffix in ("", "-wal", "-shm"):
            path = store.db_path.with_name(store.db_path.name + suffix)
            if path.exists():
                path.chmod(0o600)
        current = store._db_get_singleton(conn, KEY, State)
        state = current.model_copy(deep=True) if current else State()
        result = transition(state)
        if state != current:
            store._db_put_singleton(conn, KEY, state)
        return result


def read(store) -> State:
    with store._tx(read_only=True) as conn:
        return store._db_get_singleton(conn, KEY, State) or State()
