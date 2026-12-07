"""Concurrent refresh, reauthentication classification, and stale-write safety."""

from concurrent.futures import ThreadPoolExecutor
import json
import threading

import httpx
import pytest

from sandbox.antigravity import _oauth, _state, host_profiles
from sandbox.antigravity._models import now
from sandbox.quotas import _antigravity
from sandbox.quotas._models import QuotaError


def expire(service):
    _state.modify(service.store, lambda s: setattr(s.accounts[0].credentials, "expires_at", 0))


def test_shared_concurrent_host_operations_refresh_once_and_keep_replacement(service, signed, monkeypatch):
    account_id = signed()
    expire(service)
    entered, release = threading.Event(), threading.Event()
    calls = []
    def refresh(credentials):
        calls.append(credentials.refresh_token)
        entered.set()
        assert release.wait(3)
        return credentials.model_copy(update={"refresh_token": "replacement", "access_token": "renewed", "expires_at": now() + 3600})
    monkeypatch.setattr(_oauth, "refresh", refresh)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(service.credentials, account_id)
        assert entered.wait(3)
        second = pool.submit(service.credentials, account_id)
        release.set()
        assert first.result().refresh_token == second.result().refresh_token == "replacement"
    assert calls == ["private-refresh"]
    assert service.accounts()[0].credentials.access_token == "renewed"


@pytest.mark.parametrize("change", ["reauth", "remove"])
def test_refresh_cannot_overwrite_new_login_or_removed_account(service, signed, credentials, monkeypatch, change):
    account_id = signed()
    expire(service)
    def late_refresh(old):
        if change == "remove":
            service.remove(account_id)
        else:
            attempt = service.begin(account_id, dispatch=lambda *args: None)
            assert service.publish(account_id, attempt["id"], credentials.model_copy(update={"refresh_token": "new-login"}), "google-sub", "me@example.invalid")
        return old.model_copy(update={"refresh_token": "stale-refresh"})
    monkeypatch.setattr(_oauth, "refresh", late_refresh)
    with pytest.raises(ValueError, match="changed during authentication"):
        service.credentials(account_id)
    assert service.accounts() == [] if change == "remove" else service.accounts()[0].credentials.refresh_token == "new-login"


@pytest.mark.parametrize("revoked", [True, False])
def test_only_revoked_refresh_requires_sign_in(service, signed, monkeypatch, revoked):
    account_id = signed()
    expire(service)
    def fail(_):
        if revoked:
            raise _oauth.AuthenticationRequired("Sign in again")
        raise ValueError("Temporarily unavailable")
    monkeypatch.setattr(_oauth, "refresh", fail)
    with pytest.raises(ValueError):
        service.credentials(account_id)
    row = service.accounts()[0]
    assert row.sign_in_required is revoked
    assert row.credentials.refresh_token == "private-refresh"
    assert bool(service.export()) is not revoked


def test_runtime_refresh_is_saved_even_when_model_request_fails(service, signed, monkeypatch):
    signed()
    source = host_profiles(service.store)[0][1]
    account = _antigravity.AntigravityProfile(source)
    def run(*args, **kwargs):
        from pathlib import Path
        from types import SimpleNamespace
        auth = Path(kwargs["env"]["HOME"]) / ".gemini/antigravity-cli/antigravity-oauth-token"
        raw = json.loads(auth.read_text())
        raw["token"]["refresh_token"] = "cli-replacement"
        auth.write_text(json.dumps(raw))
        return SimpleNamespace(returncode=1, stdout=b"private model diagnostics")
    monkeypatch.setattr(_antigravity.subprocess, "run", run)
    with pytest.raises(QuotaError, match="dummy request failed"):
        account.ping()
    assert service.accounts()[0].credentials.refresh_token == "cli-replacement"


def test_writing_does_not_require_quota_endpoint_success(service, signed, monkeypatch):
    signed()
    account = _antigravity.AntigravityProfile(host_profiles(service.store)[0][1])
    monkeypatch.setattr(account, "fetch_numbers", lambda: pytest.fail("Writing must not depend on quota schema"))
    monkeypatch.setattr(account, "_run_cli", lambda *args, **kwargs: "written text")
    assert account.generate("draft") == "written text"


def test_oauth_refresh_handles_replacement_and_redacts_server_failures(credentials, monkeypatch):
    def response(code, body):
        return httpx.Response(code, json=body, request=httpx.Request("POST", _oauth.TOKEN_URL))
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: response(200, {
        "access_token": "renewed", "refresh_token": "rotated", "expires_in": 3600}))
    assert _oauth.refresh(credentials).refresh_token == "rotated"
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: response(400, {
        "error": "invalid_grant", "error_description": "private-refresh"}))
    with pytest.raises(_oauth.AuthenticationRequired) as exc:
        _oauth.refresh(credentials)
    assert "private-refresh" not in str(exc.value)
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **kw: response(503, {"private": "private-access"}))
    with pytest.raises(ValueError, match="temporarily unavailable"):
        _oauth.refresh(credentials)


def test_rotated_imported_token_survives_temporary_identity_failure(service, credentials, monkeypatch):
    monkeypatch.setenv("ANTIGRAVITY_TOKENS", '[{"name":"Imported","token":"original"}]')
    row = service.accounts()[0]
    monkeypatch.setattr(_oauth, "refresh", lambda old: credentials.model_copy(update={"refresh_token": "replacement"}))
    def unavailable(_):
        raise ValueError("Google identity is temporarily unavailable")
    monkeypatch.setattr(_oauth, "identity", unavailable)
    with pytest.raises(ValueError, match="temporarily unavailable"):
        service.credentials(row.id)
    assert service.accounts()[0].credentials.refresh_token == "replacement"
    assert service.accounts()[0].subject is None
