"""Private isolated state and native-runtime collaborators for account tests."""

import pytest

from sandbox.antigravity import AccountService
from sandbox.antigravity import _native
from sandbox.antigravity._models import Credentials, now
from sandbox.apps._store import FactoryStateStore


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTIGRAVITY_TOKENS", "[]")
    monkeypatch.setenv("ANTIGRAVITY_CLIENT_ID", "test-client")
    monkeypatch.setenv("ANTIGRAVITY_CLIENT_SECRET", "private-client")
    monkeypatch.setattr(_native, "cli_path", lambda: "/unused/native-cli")
    return AccountService(FactoryStateStore(tmp_path))


@pytest.fixture
def credentials():
    return Credentials(access_token="private-access", refresh_token="private-refresh",
                       client_id="test-client", client_secret="private-client", expires_at=now() + 3600)


@pytest.fixture
def signed(service, credentials):
    def create(name="Personal", subject="google-sub", email="me@example.invalid"):
        row = service.add(name)
        attempt = service.begin(row["id"], dispatch=lambda *args: None)
        assert service.publish(row["id"], attempt["id"], credentials, subject, email)
        return row["id"]
    return create
