"""Atomic access to the T3 Connect singleton in FactoryStateStore.factory.db."""

from typing import Callable

from ._models import ConnectState

KEY = "t3_connect"


def read(store) -> ConnectState:
    with store._tx(read_only=True) as conn:
        return store._db_get_singleton(conn, KEY, ConnectState) or ConnectState()


def modify(store, fn: Callable[[ConnectState], ConnectState]) -> ConnectState:
    with store._tx() as conn:
        # This database now contains the host's reusable OAuth refresh token.
        for path in (store.db_path, store.db_path.with_name(store.db_path.name + "-wal"),
                     store.db_path.with_name(store.db_path.name + "-shm")):
            try:
                path.chmod(0o600)
            except FileNotFoundError:
                pass
        current = store._db_get_singleton(conn, KEY, ConnectState) or ConnectState()
        updated = fn(current.model_copy(deep=True))
        if updated == current:
            return current
        updated.revision = current.revision + 1
        store._db_put_singleton(conn, KEY, updated)
        return updated

