"""Atomic secure SQLite singleton for enrolled device state."""

from ._models import DeviceState

KEY = "device_signins"


def read(store) -> DeviceState:
    with store._tx(read_only=True) as conn:
        return store._db_get_singleton(conn, KEY, DeviceState) or DeviceState()


def modify(store, fn, *, expected_account_id=None) -> DeviceState:
    with store._tx() as conn:
        for path in (store.db_path, store.db_path.with_name(store.db_path.name + "-wal"),
                     store.db_path.with_name(store.db_path.name + "-shm")):
            try:
                path.chmod(0o600)
            except FileNotFoundError:
                pass
        current = store._db_get_singleton(conn, KEY, DeviceState) or DeviceState()
        if expected_account_id is not None:
            from sandbox.t3_connect._models import ConnectState
            connect = store._db_get_singleton(conn, "t3_connect", ConnectState) or ConnectState()
            if (connect.account_user_id != expected_account_id or connect.disconnect_pending
                    or connect.reauth_required):
                return current
        updated = fn(current.model_copy(deep=True))
        if updated != current:
            updated.revision = current.revision + 1
            store._db_put_singleton(conn, KEY, updated)
        return updated
