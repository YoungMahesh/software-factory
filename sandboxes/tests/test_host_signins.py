"""Factory Host sign-in storage, reservation, and login flow contracts."""

import json
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sandbox.host_signins import HostSignInStore, HostSignIns, create_router
from sandbox.host_signins._flows import LoginFlows


def setup(tmp_path):
    store = HostSignInStore(str(tmp_path / "host.sqlite"))
    return store, HostSignIns(store)


def test_private_credentials_reservation_and_fencing(tmp_path):
    store, service = setup(tmp_path)
    row = store.create("codex", "overnight")
    store.publish_login(row["id"], store.begin_attempt(row["id"])["id"], {"auth.json": b'{"tokens":{"access_token":"secret","refresh_token":"refresh"}}'}, "user@example.test")
    assert "secret" not in json.dumps(service.list())
    with service.reserve(row["id"], "run-1", ttl_seconds=90) as lease:
        assert lease.provider == "codex"
        assert lease.files["auth.json"].startswith(b"{")
        with pytest.raises(RuntimeError, match="reserved"):
            with service.reserve(row["id"], "run-2"):
                pass
        lease.save({"auth.json": b'{"tokens":{"access_token":"rotated","refresh_token":"r2"}}'})
        store.release(row["id"], "wrong-token")
    assert service.get(row["id"])["ready"]
    with sqlite3.connect(store.path) as db:
        payload = db.execute("SELECT credentials FROM host_signins WHERE id=?", (row["id"],)).fetchone()[0]
    assert "rotated" in payload


def test_expired_or_fenced_lease_cannot_save(tmp_path):
    store, service = setup(tmp_path)
    row = store.create("claude", "claude")
    attempt = store.begin_attempt(row["id"])
    store.publish_login(row["id"], attempt["id"], {".credentials.json": b"{}", ".claude.json": b"{}"}, None)
    with service.reserve(row["id"], "runner") as lease:
        store.release(row["id"], "invalid")
        store.release(row["id"], lease.token)
        with pytest.raises(RuntimeError, match="fenced"):
            lease.save({".credentials.json": b"{}", ".claude.json": b"{}"})


def test_failed_login_preserves_previous_credentials_and_public_api(tmp_path):
    store, _ = setup(tmp_path)
    row = store.create("claude", "main")
    original = store.begin_attempt(row["id"])
    store.publish_login(row["id"], original["id"], {".credentials.json": b'{"token":"old"}', ".claude.json": b"{}"}, "old@example.test")

    def start():
        return "https://claude.example/authorize", "verifier", "state"

    app = FastAPI()
    app.include_router(create_router(store, claude_start=start, claude_exchange=lambda *args: (_ for _ in ()).throw(ValueError("sensitive token details"))))
    client = TestClient(app)
    started = client.post(f"/api/host-sign-ins/{row['id']}/login").json()
    assert started["authorization_url"].startswith("https://")
    response = client.post(f"/api/host-sign-ins/{row['id']}/login/code", json={"code": "code#state"})
    assert response.status_code == 400
    assert "sensitive" not in response.text
    assert client.get("/api/host-sign-ins").json()["sign_ins"][0]["ready"] is True
    with sqlite3.connect(store.path) as db:
        credentials = db.execute("SELECT credentials FROM host_signins WHERE id=?", (row["id"],)).fetchone()[0]
    assert "old" in credentials


def test_claude_code_flow_publishes_expected_files(tmp_path):
    store, _ = setup(tmp_path)
    row = store.create("claude", "ops")
    calls = []

    def exchange(code, state, verifier):
        calls.append((code, state, verifier))
        return b"cred", b"config", {"account": "ops@example.test"}

    app = FastAPI()
    app.include_router(create_router(store, claude_start=lambda: ("https://claude.test/auth", "v", "s"), claude_exchange=exchange))
    client = TestClient(app)
    client.post(f"/api/host-sign-ins/{row['id']}/login")
    done = client.post(f"/api/host-sign-ins/{row['id']}/login/code", json={"code": "abc#s"})
    assert done.status_code == 200
    assert calls == [("abc", "s", "v")]
    with sqlite3.connect(store.path) as db:
        payload = json.loads(db.execute("SELECT credentials FROM host_signins WHERE id=?", (row["id"],)).fetchone()[0])
    assert payload == {".credentials.json": "cred", ".claude.json": "config"}


def test_codex_dispatch_uses_device_protocol_and_saves_verified_auth(tmp_path):
    store, service = setup(tmp_path)
    row = store.create("codex", "codex-main")

    class FakeRPC:
        def __init__(self, home, active):
            self.home, self.active = home, active

        def __enter__(self):
            return self

        def request(self, method, params):
            if method == "account/login/start":
                assert params == {"type": "chatgptDeviceCode"}
                return {"verificationUrl": "https://auth.openai.com/codex/device", "userCode": "ABCD-EFGH", "loginId": "fixture"}
            return {"account": {"email": "codex@example.test"}}

        def wait_login(self, login_id):
            assert login_id == "fixture"
            assert self.active()
            (self.home / "auth.json").write_text(json.dumps({"tokens": {"access_token": "a", "refresh_token": "r"}}))

        def __exit__(self, *_):
            return None

    attempt = store.begin_attempt(row["id"])
    LoginFlows(store, codex_rpc=FakeRPC)._codex(row["id"], attempt["id"])
    public = service.get(row["id"])
    assert public["ready"] is True
    assert public["account"] == "codex@example.test"
    assert public["attempt"]["status"] == "ready"
    assert "user_code" not in public["attempt"]
