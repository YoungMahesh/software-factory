"""Claude PKCE login API, token exchange, and launcher coordination tests."""

from __future__ import annotations

import base64
import json
from types import SimpleNamespace
from fastapi.testclient import TestClient
import pytest

from sandbox.apps._store import set_default_store
from sandbox.claude_login import _oauth
from sandbox.claude_profiles import AUTH_FILE, CONFIG_FILE
from sandbox.web import create_app


@pytest.fixture
def api(pool, monkeypatch):
    set_default_store(pool.store)
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "password")
    with TestClient(create_app()) as client:
        client.headers["Authorization"] = "Basic " + base64.b64encode(b"operator:password").decode()
        yield client
    set_default_store(None)


def test_pkce_url_and_code_parsing():
    url, verifier, state = _oauth.start_pkce()
    assert url.startswith("https://claude.com/cai/oauth/authorize?")
    assert "code=true" in url
    assert "code_challenge_method=S256" in url
    assert f"state={state}" in url
    assert verifier
    assert _oauth.parse_submitted_code(f"auth-code#{state}", state) == "auth-code"
    assert _oauth.parse_submitted_code(
        f"https://platform.claude.com/oauth/code/callback?code=cb-code&state={state}",
        state,
    ) == "cb-code"
    with pytest.raises(ValueError, match="state"):
        _oauth.parse_submitted_code("raw-code-only", state)
    with pytest.raises(ValueError, match="state"):
        _oauth.parse_submitted_code("auth-code#wrong-state", state)
    with pytest.raises(ValueError, match="Paste"):
        _oauth.parse_submitted_code("   ", state)


def test_login_requires_operator_auth_and_start_returns_pkce_url_without_secrets(api):
    assert api.post("/api/claude-admin/A/login", json={}, headers={"Authorization": "Bearer x"}).status_code == 401
    first = api.post("/api/claude-admin/A/login", json={})
    again = api.post("/api/claude-admin/A/login", json={})
    assert first.status_code == again.status_code == 202
    payload = first.json()
    assert payload["id"] == again.json()["id"]
    assert payload["authorization_url"].startswith("https://claude.com/cai/oauth/authorize?")
    assert "pkce_verifier" not in payload
    assert "pkce_state" not in payload
    row = api.get("/api/claude-admin").json()["profiles"][0]
    assert row["attempt"]["id"] == payload["id"]
    assert api.post(f"/api/claude-admin/A/login/{payload['id']}/cancel", json={}).json()["status"] == "cancelled"
    assert api.get("/api/claude/profiles").status_code == 401


def test_complete_login_exchanges_code_verifies_and_publishes_credentials(api, pool, tmp_path, monkeypatch):
    binary_dir = tmp_path / "bin"
    binary_dir.mkdir()
    cli = binary_dir / "claude"
    cli.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "assert sys.argv[1:] == ['auth', 'status']\n"
        "cfg_dir = os.environ['CLAUDE_CONFIG_DIR']\n"
        "assert json.load(open(cfg_dir + '/.credentials.json'))['claudeAiOauth']['accessToken'] == 'secret-acc'\n"
        "print(json.dumps({'loggedIn': True}))\n"
    )
    cli.chmod(0o755)
    monkeypatch.setenv("PATH", str(binary_dir) + ":" + "/usr/bin:/bin")

    def fake_post(url, json=None, timeout=None):
        assert url == _oauth.TOKEN_URL
        return SimpleNamespace(
            is_success=True,
            json=lambda: {
                "access_token": "secret-acc",
                "refresh_token": "secret-ref",
                "expires_in": 28800,
                "account": {"accountUuid": "acc-1", "emailAddress": "alice@example.test"},
                "subscription_type": "max",
                "rate_limit_tier": "default_claude_max_5x",
            },
        )

    monkeypatch.setattr(_oauth.httpx, "post", fake_post)
    attempt = api.post("/api/claude-admin/B/login", json={}).json()
    state = pool.hold(attempt["id"], "B").pkce()["state"]

    # Wrong state leaves attempt pending so operator can fix the pasted value.
    bad_state = api.post(f"/api/claude-admin/B/login/{attempt['id']}/complete", json={"code": "c#wrong"})
    assert bad_state.status_code == 400
    assert api.get("/api/claude-admin").json()["profiles"][1]["attempt"]["status"] == "starting"

    ok = api.post(f"/api/claude-admin/B/login/{attempt['id']}/complete", json={"code": f"valid-code#{state}"})
    assert ok.status_code == 200
    assert ok.json()["status"] == "succeeded"
    pool_row = api.get("/api/claude-admin").json()["profiles"][1]
    assert pool_row["saved_login"] is True
    assert pool_row["account"] == "alice@example.test"
    assert "secret-acc" not in json.dumps(pool_row)
    creds = json.loads(pool.volume("B").files[AUTH_FILE])
    cfg = json.loads(pool.volume("B").files[CONFIG_FILE])
    assert creds["claudeAiOauth"]["refreshToken"] == "secret-ref"
    assert cfg["hasCompletedOnboarding"] is True
    assert cfg["oauthAccount"]["emailAddress"] == "alice@example.test"


def test_exchange_failure_preserves_old_credentials_and_marks_failed(api, pool, monkeypatch):
    pool.volume().files[AUTH_FILE] = b"old-creds"
    pool.volume().files[CONFIG_FILE] = b"old-config"
    attempt = api.post("/api/claude-admin/A/login", json={}).json()
    state = pool.hold(attempt["id"], "A").pkce()["state"]
    monkeypatch.setattr(_oauth.httpx, "post", lambda *a, **kw: SimpleNamespace(is_success=False, json=lambda: {"error": "bad"}))

    resp = api.post(f"/api/claude-admin/A/login/{attempt['id']}/complete", json={"code": f"bad#{state}"})
    assert resp.status_code == 400
    assert pool.volume().files[AUTH_FILE] == b"old-creds"
    assert pool.volume().files[CONFIG_FILE] == b"old-config"
    assert api.get("/api/claude-admin").json()["profiles"][0]["attempt"]["status"] == "failed"


def test_refresh_credentials_updates_tokens_and_preserves_metadata(monkeypatch):
    monkeypatch.setattr(
        _oauth.httpx,
        "post",
        lambda *a, **kw: SimpleNamespace(
            is_success=True,
            json=lambda: {"access_token": "acc-2", "refresh_token": "ref-2", "expires_in": 3600},
        ),
    )
    old = json.dumps({"claudeAiOauth": {"accessToken": "acc-1", "refreshToken": "ref-1", "subscriptionType": "max"}}).encode()
    refreshed = json.loads(_oauth.refresh_credentials(old))["claudeAiOauth"]
    assert refreshed["accessToken"] == "acc-2"
    assert refreshed["refreshToken"] == "ref-2"
    assert refreshed["subscriptionType"] == "max"
    assert refreshed["expiresAt"] > 0

def test_status_reads_hold_the_state_lock_only_when_reconcile_is_needed(api, pool, monkeypatch):
    held = []
    real_open = pool.backend.open_volume

    def watch(*args, **kwargs):
        # Volumes are inspected from worker threads, so another thread failing to take the lock means it is held.
        free = pool.store._lock.acquire(blocking=False)
        if free:
            pool.store._lock.release()
        held.append(not free)
        return real_open(*args, **kwargs)

    monkeypatch.setattr(pool.backend, "open_volume", watch)
    assert api.get("/api/claude-admin").status_code == 200
    assert held and not any(held)

    assert api.post("/api/claude-admin/A/login", json={}).status_code == 202
    held.clear()
    active = api.get("/api/claude-admin")
    assert active.json()["profiles"][0]["state"] == "login"
    assert held and not any(held)

    pool.backend.advance(minutes=16)  # the login lease expired: status must settle it under the lock
    held.clear()
    reconciled = api.get("/api/claude-admin")
    assert reconciled.status_code == 200
    assert any(held)
    assert reconciled.json()["profiles"][0]["attempt"]["status"] == "expired"



def test_refresh_route_clears_stale_claim_for_sandbox_profiles_only(api, pool):
    volume = pool.volume()
    volume.files["/owner.json"] = json.dumps({"name": "gone", "app": "repo", "id": None}).encode()
    pool.backend.sandboxes["gone"] = "absent"
    response = api.post("/api/claude-admin/A/refresh", json={})
    assert response.status_code == 200
    assert response.json() == {"label": "A", "result": "cleared", "owner": "gone"}
    assert "/owner.json" not in volume.files
    assert api.post("/api/claude-admin/B/refresh", json={}).status_code == 409
