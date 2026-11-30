import pytest


@pytest.fixture(autouse=True)
def _quota_environment(monkeypatch):
    """Codex B is configured by default; an ambient Claude pool must not add an unmocked Claude check."""
    monkeypatch.setenv("CODEX_PROFILE_VOLUME_PREFIX", "profiles")
    monkeypatch.delenv("CLAUDE_PROFILE_VOLUME_PREFIX", raising=False)
    from sandbox.quotas import _runner
    monkeypatch.setattr(_runner, "sleep", lambda _: None)
