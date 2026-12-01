from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from quota_support import NOW, set_clock
from sandbox.apps._store import FactoryStateStore
from sandbox.quotas._models import QuotaNumbers, Window


@pytest.fixture(autouse=True)
def _quota_environment(monkeypatch):
    """Codex B is configured by default; an ambient Claude pool or OpenCode key must not add an unmocked check."""
    monkeypatch.setenv("CODEX_PROFILE_VOLUME_PREFIX", "profiles")
    monkeypatch.delenv("CLAUDE_PROFILE_VOLUME_PREFIX", raising=False)
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    from sandbox.quotas import _runner
    monkeypatch.setattr(_runner, "sleep", lambda _: None)


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A state store with its clock frozen at NOW."""
    set_clock(monkeypatch, NOW)
    return FactoryStateStore(tmp_path)


@pytest.fixture
def accounts(monkeypatch):
    """One Antigravity account ("custom") and Codex B, both reporting a full five-hour window."""
    from sandbox.quotas import _runner
    account = MagicMock()
    account.fetch_numbers.return_value = QuotaNumbers(five_hour=Window(remaining_pct=100), weekly=Window(remaining_pct=50))
    monkeypatch.setattr(_runner._antigravity, "configured_profiles", lambda store=None: [("custom", "secret")])
    monkeypatch.setattr(_runner._antigravity, "AntigravityProfile", lambda _: account)

    @contextmanager
    def codex(store):
        yield account

    monkeypatch.setattr(_runner._codex, "open_profile", codex)
    return account
