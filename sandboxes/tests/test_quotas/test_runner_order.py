"""Characterization: the Quota Refresher's account order and skip behavior (Antigravity, then Codex and Claude B, then OpenCode)."""

import pytest

from sandbox.quotas import _runner
from sandbox.quotas._models import ProfileResult, QuotaError


@pytest.fixture
def recorded(monkeypatch):
    """Record each account the runner checks, in order, without touching any provider."""
    calls = []

    def fake_check(store, run, provider, name, open_profile, display_name=None):
        calls.append((provider, name))
        return ProfileResult(provider=provider, profile=name, action="pinged")

    monkeypatch.setattr(_runner, "_check_profile", fake_check)
    monkeypatch.setattr(_runner._antigravity, "configured_profiles",
                        lambda store=None: [("first", "t1"), ("second", "t2")])
    monkeypatch.setattr(_runner._opencode, "signed_in", lambda store: True)
    monkeypatch.setenv("CODEX_PROFILE_VOLUME_PREFIX", "profiles")
    monkeypatch.setenv("CLAUDE_PROFILE_VOLUME_PREFIX", "claude-profiles")
    return calls


def test_every_configured_account_is_checked_in_refresher_order(store, recorded):
    run = store.claim_quota_run("check")
    result = _runner.execute_refresh(store, run)
    assert recorded == [("antigravity", "first"), ("antigravity", "second"),
                        ("codex", "B"), ("claude", "B"), ("opencode", "Sign-in")]
    assert result.last_run.status == "ok"


def test_unconfigured_pools_and_signed_out_opencode_are_skipped(store, recorded, monkeypatch):
    monkeypatch.delenv("CLAUDE_PROFILE_VOLUME_PREFIX", raising=False)
    monkeypatch.setattr(_runner._opencode, "signed_in", lambda store: False)
    run = store.claim_quota_run("check")
    _runner.execute_refresh(store, run)
    assert recorded == [("antigravity", "first"), ("antigravity", "second"), ("codex", "B")]


def test_antigravity_configuration_error_is_one_row_and_does_not_stop_the_run(store, recorded, monkeypatch):
    def broken(store=None):
        raise QuotaError("Antigravity accounts are misconfigured")

    monkeypatch.setattr(_runner._antigravity, "configured_profiles", broken)
    run = store.claim_quota_run("check")
    result = _runner.execute_refresh(store, run)
    assert recorded == [("codex", "B"), ("claude", "B"), ("opencode", "Sign-in")]
    assert [(row.provider, row.profile, row.action) for row in result.profiles[:1]] == [
        ("antigravity", "Configuration", "error")]
    assert result.last_run.status == "partial"
