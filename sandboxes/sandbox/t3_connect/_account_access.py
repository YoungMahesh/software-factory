"""Shared, serialized access to the saved T3 Connect account token."""

from __future__ import annotations

import threading
from contextlib import contextmanager

_locks_guard = threading.Lock()
_locks: dict[str, threading.RLock] = {}


def _lock(store):
    key = str(store.db_path.resolve())
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


@contextmanager
def serialized(store):
    """Use the same renewal lock from the Connect worker and account-scoped clients."""
    with _lock(store):
        yield
