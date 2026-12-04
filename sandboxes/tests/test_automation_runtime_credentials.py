import json
import sqlite3
from types import SimpleNamespace

import pytest

from sandbox.automation_runtime._credentials import RuntimeCredentials
from sandbox.host_signins import HostSignInStore


def _ready(store, provider, name, files):
    row = store.create(provider, name)
    attempt = store.begin_attempt(row["id"])
    store.publish_login(row["id"], attempt["id"], files, None)
    return row["id"]


def test_stages_only_available_entries_and_preserves_selection(tmp_path):
    store = HostSignInStore(str(tmp_path / "factory.sqlite"))
    codex = _ready(store, "codex", "A", {"auth.json": b'{"tokens":{"access_token":"a","refresh_token":"r"}}'})
    task = SimpleNamespace(models=[
        {"provider": "codex", "sign_in_id": codex, "model": "asked-model", "options": {"reasoningEffort": "high"}},
        {"provider": "claude", "sign_in_id": "missing", "model": "claude-requested", "options": {}},
    ])
    state = tmp_path / "run-state"
    with RuntimeCredentials(SimpleNamespace(db_path=store.path), task, "run-1", state, 300) as credentials:
        settings = json.loads((state / "t3/userdata/settings.json").read_text())
        assert settings["providerInstances"]["host-" + codex] == {
            "driver": "codex", "enabled": True, "config": {"binaryPath": "/usr/local/bin/codex",
            "setupMode": "existing", "homePath": f"/state/profiles/{codex}"},
        }
        assert settings["providerInstances"]["opencode"]["enabled"] is False
        assert credentials.selection(task.models[0]) == {
            "instanceId": "host-" + codex, "model": "asked-model", "options": {"reasoningEffort": "high"},
        }
        assert credentials.unavailable == [{"provider": "claude", "sign_in_id": "missing", "reason": "Saved Sign-in is unavailable"}]
        assert (state / "profiles" / codex / "auth.json").stat().st_mode & 0o777 == 0o600
        credentials.save()
    assert (state / "profiles" / codex / "auth.json").exists()


def test_characterizes_run_start_files_before_spec_delivery(tmp_path):
    store = HostSignInStore(str(tmp_path / "factory.sqlite"))
    task = SimpleNamespace(models=[])
    state = tmp_path / "run-state"

    with RuntimeCredentials(SimpleNamespace(db_path=store.path), task, "run-1", state, 300):
        settings = json.loads((state / "t3/userdata/settings.json").read_text())
        assert settings == RuntimeCredentials._base_settings()
        assert not (state / "etc/codex/config.toml").exists()
        assert not (state / "etc/claude-code/CLAUDE.md").exists()
        assert not (state / "etc/claude-code/managed-settings.json").exists()


def test_save_rejects_missing_malformed_or_symlinked_auth_without_publishing(tmp_path):
    store = HostSignInStore(str(tmp_path / "factory.sqlite"))
    codex = _ready(store, "codex", "A", {"auth.json": b'{"tokens":{"access_token":"a","refresh_token":"r"}}'})
    task = SimpleNamespace(models=[{"provider": "codex", "sign_in_id": codex, "model": "m", "options": {}}])
    state = tmp_path / "state"
    with RuntimeCredentials(SimpleNamespace(db_path=store.path), task, "run-1", state, 300) as credentials:
        auth = state / "profiles" / codex / "auth.json"
        auth.write_text("{}")
        with pytest.raises(ValueError, match="incomplete"):
            credentials.save()
        auth.unlink()
        outside = tmp_path / "outside"
        outside.write_text('{"tokens":{"access_token":"new","refresh_token":"r2"}}')
        auth.symlink_to(outside)
        with pytest.raises(ValueError, match="unsafe"):
            credentials.save()
    with sqlite3.connect(store.path) as db:
        assert "new" not in db.execute("SELECT credentials FROM host_signins WHERE id=?", (codex,)).fetchone()[0]


def test_host_signin_reservation_can_be_reattached_only_by_same_run(tmp_path):
    store = HostSignInStore(str(tmp_path / "factory.sqlite"))
    sign_in = _ready(store, "codex", "A", {"auth.json": b'{"tokens":{"access_token":"a","refresh_token":"r"}}'})
    with sqlite3.connect(store.path) as db:
        assert "reservation_owner" in {row[1] for row in db.execute("PRAGMA table_info(host_signins)")}
    token, _, ready, reattached = store.credentials(sign_in, 300, "run-1")
    assert ready
    assert not reattached
    token2, _, _, reattached = store.credentials(sign_in, 300, "run-1")
    assert token2 == token and reattached
    with pytest.raises(RuntimeError, match="reserved"):
        store.credentials(sign_in, 300, "run-2")
    store.release(sign_in, token)


def test_recovery_keeps_rotated_credentials_not_yet_saved_by_previous_worker(tmp_path):
    store = HostSignInStore(str(tmp_path / "factory.sqlite"))
    key = _ready(store, "codex", "A", {"auth.json": b'{"tokens":{"access_token":"old","refresh_token":"r"}}'})
    task = SimpleNamespace(models=[{"provider": "codex", "sign_in_id": key, "model": "m", "options": {}}])
    state = tmp_path / "state"
    first = RuntimeCredentials(SimpleNamespace(db_path=store.path), task, "run-1", state, 300).__enter__()
    auth = state / "profiles" / key / "auth.json"
    auth.write_text('{"tokens":{"access_token":"rotated","refresh_token":"new-refresh"}}')
    try:
        with RuntimeCredentials(SimpleNamespace(db_path=store.path), task, "run-1", state, 300) as recovered:
            assert json.loads(auth.read_text())["tokens"]["access_token"] == "rotated"
            recovered.save()
    finally:
        first.__exit__(None, None, None)
    with sqlite3.connect(store.path) as db:
        saved = db.execute("SELECT credentials FROM host_signins WHERE id=?", (key,)).fetchone()[0]
    assert "rotated" in saved


def test_claude_maps_to_t3_driver_and_exhausted_quota_state_is_surfaced(tmp_path):
    from datetime import datetime, timedelta, timezone
    store = HostSignInStore(str(tmp_path / "factory.sqlite"))
    claude = _ready(store, "claude", "C", {".credentials.json": b'{"accessToken":"a","refreshToken":"r"}', ".claude.json": b"{}"})
    future = datetime.now(timezone.utc) + timedelta(hours=2)
    quota_state = SimpleNamespace(profiles=[
        SimpleNamespace(provider="claude", profile=claude, display_name=None,
                        quota=SimpleNamespace(five_hour=SimpleNamespace(remaining_pct=0, reset_at=future),
                                              weekly=SimpleNamespace(remaining_pct=50, reset_at=future)))
    ])
    task = SimpleNamespace(models=[{"provider": "claude", "sign_in_id": claude, "model": "claude-opus-5-5", "options": {"effort": "high"}}])
    state = tmp_path / "state"
    with RuntimeCredentials(SimpleNamespace(db_path=store.path, get_quota_state=lambda: quota_state), task, "run-2", state, 300) as creds:
        settings = json.loads((state / "t3/userdata/settings.json").read_text())
        assert settings["providerInstances"]["host-" + claude]["driver"] == "claudeAgent"
        assert creds.quota_key(task.models[0]) in creds.exhausted_quotas

