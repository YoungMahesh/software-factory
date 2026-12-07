"""The per-session and per-cache locks are bounded by active work, not history."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sandbox.issue_workspace._locks import KeyedLocks


def test_completed_keys_are_pruned_immediately():
    locks = KeyedLocks()
    with locks.hold("session-a"):
        assert len(locks) == 1
    assert len(locks) == 0


def test_concurrent_holders_share_one_lock_and_the_last_release_prunes_it():
    locks = KeyedLocks()
    barrier = Barrier(2)

    def hold():
        barrier.wait()
        with locks.hold("session-a"):
            return len(locks)

    with ThreadPoolExecutor(max_workers=2) as pool:
        sizes = list(pool.map(lambda _: hold(), range(2)))
    assert sizes == [1, 1]
    assert len(locks) == 0


def test_distinct_keys_do_not_accumulate_after_use():
    locks = KeyedLocks()
    for index in range(100):
        with locks.hold(f"session-{index}"):
            pass
    assert len(locks) == 0
