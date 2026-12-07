"""Bounded per-key locks with no completed-entry residue.

The issue workspace serializes work per session and per repository cache path in
one process. A plain dictionary of locks would grow with every request and keep
test state alive; this pool removes each entry when its last holder releases it.
Concurrent holders share one lock because the entry is only removed at zero.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager


class KeyedLocks:
    """One re-entrant-free lock per active key, released and pruned on exit."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._entries: dict[str, tuple[threading.Lock, int]] = {}

    @contextmanager
    def hold(self, key: str):
        with self._guard:
            lock, users = self._entries.get(key, (threading.Lock(), 0))
            self._entries[key] = (lock, users + 1)
        try:
            with lock:
                yield
        finally:
            with self._guard:
                lock, users = self._entries[key]
                if users <= 1:
                    del self._entries[key]
                else:
                    self._entries[key] = (lock, users - 1)

    def __len__(self) -> int:
        with self._guard:
            return len(self._entries)
