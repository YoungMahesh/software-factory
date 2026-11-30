"""Exercise Claude login exclusion, concurrency, credential preservation, and fencing."""

from concurrent.futures import ThreadPoolExecutor
import json

import pytest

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
    attempt = pool.begin()["attempt"]
    pool.hold(attempt["id"]).cancel()
    with pytest.raises(ValueError, match="current"):
        pool.hold(attempt["id"]).claim_complete()
    assert volume.files[AUTH_FILE] == b"old-creds"
    assert volume.files[CONFIG_FILE] == b"old-cfg"
    assert pool.status()["profiles"][0]["state"] == "available"


def test_concurrent_starts_resume_single_attempt_and_pkce_state(pool):
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: pool.begin(), range(4)))
    assert len({r["attempt"]["id"] for r in results}) == 1
    assert len({r["attempt"]["authorization_url"] for r in results}) == 1
    assert not any(r["dispatch"] for r in results)


def test_expired_attempt_cannot_be_claimed_or_published(pool):
    attempt = pool.begin()["attempt"]
    pool.backend.advance(minutes=16)
    with pytest.raises(ValueError, match="current"):
        pool.hold(attempt["id"]).claim_complete()
    assert pool.status()["profiles"][0]["attempt"]["status"] == "expired"
    new = pool.begin()["attempt"]
    assert new["id"] != attempt["id"]
    assert AUTH_FILE not in pool.volume().files


def test_sandbox_allocator_obeys_login_reservations_and_never_uses_b(pool):
    pool.begin("A")
    pool.begin("C")
    assert pool.claim(name="new") is None
    assert pool.status()["profiles"][1]["state"] == "available"
    pool.hold(pool.status()["profiles"][0]["attempt"]["id"], "A").cancel()
    selected = pool.claim(name="new")
    assert selected["label"] == "A"
    assert json.loads(pool.volume().files["/owner.json"])["name"] == "new"
    with pytest.raises(ValueError, match="unavailable"):
        pool.begin("A")


def test_success_persists_account_without_leaking_tokens_in_state(pool):
    attempt = pool.begin()["attempt"]
    hold = pool.hold(attempt["id"])
    hold.claim_complete()
    res = hold.publish(CREDS, CFG, "alice@example.test")
    assert res["status"] == "succeeded"
    row = pool.status()["profiles"][0]
    assert row["saved_login"] is True
    assert row["account"] == "alice@example.test"
    assert "new-acc" not in json.dumps(row)
    assert b"new-acc" not in pool.store.db_path.read_bytes()


def test_workspace_environment_and_testing_scopes_are_independent(pool):
    ids = {
        pool.begin(scope=scope)["attempt"]["id"]
        for scope in ({"profile": "one"}, {"profile": "two"}, {"profile": "one", "testing": True})
    }
    assert len(ids) == 3
    assert {k[1] for k in pool.volumes} == {"dev", "prod"}
    assert any(k[2] == "test-claude-profiles-a" for k in pool.volumes)
    with pytest.raises(ValueError, match="Choose"):
        pool.begin(scope={"profile": "all"})


def test_ambiguous_upload_stays_unknown_until_digest_reconciles(pool):
    attempt = pool.begin()["attempt"]
    volume = pool.volume()
    volume.upload_error = True
    hold = pool.hold(attempt["id"])
    hold.claim_complete()
    res = hold.publish(CREDS, CFG, "alice@example.test")
    assert res["status"] == "unknown"
    with pytest.raises(ValueError, match="unavailable"):
        pool.begin()
    volume.files[AUTH_FILE] = CREDS
    volume.files[CONFIG_FILE] = CFG
    row = pool.status()["profiles"][0]
    assert row["attempt"]["status"] == "succeeded"
    assert row["account"] == "alice@example.test"
    assert row["state"] == "available"


def test_cancel_works_when_modal_volume_inspection_fails(pool, monkeypatch):
    attempt = pool.begin()["attempt"]

    def offline(*args, **kwargs):
        raise OSError("offline")

    monkeypatch.setattr(pool.backend, "open_volume", offline)
    pkce = pool.hold(attempt["id"]).pkce()
    assert pkce["label"] == "A"
    assert pool.hold(attempt["id"]).cancel()["status"] == "cancelled"
    with pytest.raises(ValueError, match="current"):
        pool.hold(attempt["id"]).pkce()


def test_abandoned_code_exchange_expires_and_allows_dashboard_retry(pool):
    attempt = pool.begin()["attempt"]
    pool.hold(attempt["id"]).claim_complete()
    pool.backend.advance(minutes=16)
    row = pool.status()["profiles"][0]
    assert row["attempt"]["status"] == "expired"
    assert row["state"] == "available"
    replacement = pool.begin()["attempt"]
    assert replacement["id"] != attempt["id"]
    with pytest.raises(ValueError, match="current"):
        pool.hold(attempt["id"]).publish(CREDS, CFG)
    assert AUTH_FILE not in pool.volume().files
