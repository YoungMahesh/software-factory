"""Exercise Claude login exclusion, concurrency, credential preservation, and fencing."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json

import pytest

from sandbox.claude_login import _authority
from sandbox.claude_login._models import Attempt, Record, now
from sandbox.claude_profiles import AUTH_FILE, CONFIG_FILE

CREDS = b'{"claudeAiOauth":{"accessToken":"new-acc","refreshToken":"new-ref","expiresAt":9999999999999}}'
CFG = b'{"hasCompletedOnboarding":true,"oauthAccount":{"emailAddress":"alice@example.test"}}'


def test_pkce_secrets_are_record_only_and_round_trip_sqlite(pool):
    attempt = Attempt(id="a", started_at=now(), expires_at=now())
    record = Record(attempt=attempt, pkce_state="private-state", pkce_verifier="private-verifier")
    assert "pkce_state" not in attempt.model_dump()
    assert "pkce_verifier" not in attempt.model_dump()
    with pool.store._tx() as conn:
        pool.store._db_put_profile_record(conn, "record-key", record, "claude")
    with pool.store._tx(read_only=True) as conn:
        loaded = pool.store._db_get_profile_record(conn, "record-key", "claude")
    assert loaded == record


def test_cancelled_attempt_preserves_credentials_and_fences_completion(pool):
    volume = pool.volume()
    volume.files[AUTH_FILE] = b"old-creds"
    volume.files[CONFIG_FILE] = b"old-cfg"
    attempt = pool.op("start")["attempt"]
    pool.op("cancel", attempt_id=attempt["id"])
    with pytest.raises(ValueError, match="current"):
        pool.op("claim_complete", attempt_id=attempt["id"])
    assert volume.files[AUTH_FILE] == b"old-creds"
    assert volume.files[CONFIG_FILE] == b"old-cfg"
    assert pool.op("status")["profiles"][0]["state"] == "available"


def test_concurrent_starts_resume_single_attempt_and_pkce_state(pool):
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: pool.op("start"), range(4)))
    assert len({r["attempt"]["id"] for r in results}) == 1
    assert len({r["attempt"]["authorization_url"] for r in results}) == 1


def test_expired_attempt_cannot_be_claimed_or_published(pool, monkeypatch):
    attempt = pool.op("start")["attempt"]
    future = _authority.now() + timedelta(minutes=16)
    monkeypatch.setattr(_authority, "now", lambda: future)
    with pytest.raises(ValueError, match="current"):
        pool.op("claim_complete", attempt_id=attempt["id"])
    assert pool.op("status")["profiles"][0]["attempt"]["status"] == "expired"
    new = pool.op("start")["attempt"]
    assert new["id"] != attempt["id"]
    assert AUTH_FILE not in pool.volume().files


def test_sandbox_allocator_obeys_login_reservations_and_never_uses_b(pool):
    pool.op("start", label="A")
    pool.op("start", label="C")
    assert pool.op("reserve_sandbox", name="new", app="repo") is None
    assert pool.op("status")["profiles"][1]["state"] == "available"
    aid = pool.op("status")["profiles"][0]["attempt"]["id"]
    pool.op("cancel", label="A", attempt_id=aid)
    selected = pool.op("reserve_sandbox", name="new", app="repo")
    assert selected["label"] == "A"
    assert json.loads(pool.volume().files["/owner.json"])["name"] == "new"
    with pytest.raises(ValueError, match="unavailable"):
        pool.op("start", label="A")


def test_quota_and_login_exclude_each_other_and_fence_writeback(pool, monkeypatch):
    token = pool.op("quota_claim", label="B")["token"]
    with pytest.raises(ValueError, match="unavailable"):
        pool.op("start", label="B")
    pool.op("quota_publish", label="B", token=token, credentials=CREDS)
    assert pool.volume("B").files[AUTH_FILE] == CREDS
    future = _authority.now() + timedelta(minutes=13)
    monkeypatch.setattr(_authority, "now", lambda: future)
    pool.op("start", label="B")
    with pytest.raises(ValueError, match="reservation"):
        pool.op("quota_publish", label="B", token=token, credentials=b"late")
    with pytest.raises(ValueError, match="unavailable"):
        pool.op("quota_claim", label="B")
    assert pool.volume("B").files[AUTH_FILE] == CREDS


def test_success_persists_account_without_leaking_tokens_in_state(pool):
    attempt = pool.op("start")["attempt"]
    pool.op("claim_complete", attempt_id=attempt["id"])
    res = pool.op("publish", attempt_id=attempt["id"], credentials=CREDS, config=CFG, account="alice@example.test")
    assert res["status"] == "succeeded"
    row = pool.op("status")["profiles"][0]
    assert row["saved_login"] is True
    assert row["account"] == "alice@example.test"
    assert "new-acc" not in json.dumps(row)
    assert b"new-acc" not in pool.store.db_path.read_bytes()


def test_workspace_environment_and_testing_scopes_are_independent(pool):
    ids = {
        pool.op("start", scope=scope)["attempt"]["id"]
        for scope in ({"profile": "one"}, {"profile": "two"}, {"profile": "one", "testing": True})
    }
    assert len(ids) == 3
    assert {k[1] for k in pool.volumes} == {"dev", "prod"}
    assert any(k[2] == "test-claude-profiles-a" for k in pool.volumes)
    with pytest.raises(ValueError, match="Choose"):
        pool.op("start", scope={"profile": "all"})


def test_ambiguous_upload_stays_unknown_until_digest_reconciles(pool):
    attempt = pool.op("start")["attempt"]
    volume = pool.volume()
    volume.upload_error = True
    pool.op("claim_complete", attempt_id=attempt["id"])
    res = pool.op("publish", attempt_id=attempt["id"], credentials=CREDS, config=CFG, account="alice@example.test")
    assert res["status"] == "unknown"
    with pytest.raises(ValueError, match="unavailable"):
        pool.op("start")
    volume.files[AUTH_FILE] = CREDS
    volume.files[CONFIG_FILE] = CFG
    row = pool.op("status")["profiles"][0]
    assert row["attempt"]["status"] == "succeeded"
    assert row["account"] == "alice@example.test"
    assert row["state"] == "available"


def test_unknown_quota_save_blocks_release_until_digest_matches(pool):
    volume = pool.volume("B")
    volume.upload_error = True
    token = pool.op("quota_claim", label="B")["token"]
    with pytest.raises(ValueError, match="uncertain"):
        pool.op("quota_publish", label="B", token=token, credentials=CREDS)
    assert pool.op("quota_release", label="B", token=token) is False
    with pytest.raises(ValueError, match="unavailable"):
        pool.op("start", label="B")
    volume.files[AUTH_FILE] = CREDS
    assert pool.op("status")["profiles"][1]["state"] == "available"
    assert pool.op("start", label="B")["attempt"]["id"]


def test_cancel_works_when_modal_volume_inspection_fails(pool, monkeypatch):
    attempt = pool.op("start")["attempt"]
    monkeypatch.setattr(_authority, "list_profiles", lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))
    pkce = pool.op("get_pkce", attempt_id=attempt["id"])
    assert pkce["label"] == "A"
    assert pool.op("cancel", attempt_id=attempt["id"])["status"] == "cancelled"
    with pytest.raises(ValueError, match="current"):
        pool.op("get_pkce", attempt_id=attempt["id"])


def test_abandoned_code_exchange_expires_and_allows_dashboard_retry(pool, monkeypatch):
    attempt = pool.op("start")["attempt"]
    pool.op("claim_complete", attempt_id=attempt["id"])
    future = _authority.now() + timedelta(minutes=16)
    monkeypatch.setattr(_authority, "now", lambda: future)
    row = pool.op("status")["profiles"][0]
    assert row["attempt"]["status"] == "expired"
    assert row["state"] == "available"
    replacement = pool.op("start")["attempt"]
    assert replacement["id"] != attempt["id"]
    with pytest.raises(ValueError, match="current"):
        pool.op("publish", attempt_id=attempt["id"], credentials=CREDS, config=CFG)
    assert AUTH_FILE not in pool.volume().files
