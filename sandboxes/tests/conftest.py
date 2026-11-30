"""Keep unit tests out of operator HTTP endpoints, provider profiles, and host SQLite state."""

from unittest.mock import patch

import pytest

from profile_pool_support import build_harness

from sandbox.apps._store import set_default_store


@pytest.fixture(autouse=True)
def isolate_factory_state_db(tmp_path, monkeypatch):
    """Redirects default SQLite persistence away from ~/.modal/factory-state during pytest."""
    monkeypatch.setenv("FACTORY_STATE_DB_PATH", str(tmp_path / "factory.db"))
    set_default_store(None)
    yield
    set_default_store(None)


@pytest.fixture(autouse=True)
def block_unmocked_http():
    # A local .env once made a missing-endpoint test provision a real sandbox.
    # Explicit HTTP mocks still override this guard inside individual tests.
    error = AssertionError("Unit test attempted an unmocked HTTP request; inject a transport adapter.")
    with (
        patch("urllib.request.urlopen", side_effect=error),
        patch("httpx.HTTPTransport.handle_request", side_effect=error),
        patch("httpx.AsyncHTTPTransport.handle_async_request", side_effect=error),
    ):
        yield


@pytest.fixture(autouse=True)
def mock_codex_profile_assignment():
    with patch("sandbox.launcher.prepare_profile", return_value=None) as prepare:
        yield prepare


@pytest.fixture(autouse=True)
def mock_claude_profile_assignment():
    with patch("sandbox.launcher.prepare_claude_profile", return_value=None) as prepare:
        yield prepare


@pytest.fixture
def codex_pool(tmp_path, monkeypatch):
    return build_harness("codex", tmp_path, monkeypatch)


@pytest.fixture
def claude_pool(tmp_path, monkeypatch):
    return build_harness("claude", tmp_path, monkeypatch)


@pytest.fixture(params=["codex", "claude"])
def pool(request, tmp_path, monkeypatch):
    """The same Profile Pool behaviour, once per provider."""
    return build_harness(request.param, tmp_path, monkeypatch)
