"""Shared clock for Quota Refresher tests: 15:00 UTC is 20:30 in Asia/Kolkata, outside the default No-ping Period."""

from datetime import datetime, timezone

from sandbox.quotas import _runner, _state

NOW = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)


def set_clock(monkeypatch, moment):
    """The state store and the runner each read their own `utc_now`; move both together."""
    monkeypatch.setattr(_state, "utc_now", lambda: moment)
    monkeypatch.setattr(_runner, "utc_now", lambda: moment)
