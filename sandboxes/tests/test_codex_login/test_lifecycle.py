"""Exercise exclusion, retries, credential preservation, and stale worker fencing for Codex logins."""

from concurrent.futures import ThreadPoolExecutor
import json

import pytest

from sandbox.codex_profiles import AUTH_FILE

AUTH = b'{"tokens":{"access_token":"new-access","refresh_token":"new-refresh"}}'


def test_cancelled_replacement_preserves_credentials_and_fences_late_worker(pool):
    volume = pool.volume()
    volume.files[AUTH_FILE] = b"old-session"
    attempt = pool.begin()["attempt"]
    hold = pool.hold(attempt["id"])
    assert hold.worker_claim()
    assert not hold.worker_claim()
    hold.cancel()
    assert not hold.publish(AUTH)
    assert volume.files[AUTH_FILE] == b"old-session"
    assert pool.status()["profiles"][0]["state"] == "available"


def test_concurrent_clicks_and_page_reopen_resume_one_attempt(pool):
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: pool.begin(), range(4)))
    assert len({result["attempt"]["id"] for result in results}) == 1
    assert sum(result["dispatch"] for result in results) == 1
    result = pool.status()
    assert result["modal_profile"] == "one"
    assert result["environment"] == "dev"
    assert result["profiles"][0]["attempt"]["id"] == results[0]["attempt"]["id"]


def test_expired_worker_cannot_publish_or_cancel_a_successor(pool):
    attempt = pool.begin()["attempt"]
    pool.backend.advance(minutes=16)
    assert pool.hold(attempt["id"]).poll()["status"] == "expired"
    new = pool.begin()["attempt"]
    with pytest.raises(ValueError, match="current"):
        pool.hold(attempt["id"]).publish(AUTH)
    assert pool.hold(new["id"]).poll()["status"] == "starting"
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


def test_success_is_persisted_with_identity_but_without_credentials_in_state(pool):
    attempt = pool.begin()["attempt"]
    hold = pool.hold(attempt["id"])
    hold.device("https://auth.openai.com/codex/device", "1234")
    assert hold.publish(AUTH, "alice@example.test")
    result = pool.status()["profiles"][0]
    assert result["saved_login"]
    assert result["account"] == "alice@example.test"
    assert result["attempt"]["status"] == "succeeded"
    assert result["attempt"]["user_code"] is None
    assert "new-access" not in json.dumps(result)
    assert b"new-access" not in pool.store.db_path.read_bytes()


def test_workspace_environment_and_testing_scopes_are_independent(pool):
    ids = {pool.begin(scope=scope)["attempt"]["id"] for scope in (
        {"profile": "one"}, {"profile": "two"}, {"profile": "one", "testing": True})}
    assert len(ids) == 3
    assert {key[1] for key in pool.volumes} == {"dev", "prod"}
    assert any(key[2] == "test-profiles-a" for key in pool.volumes)
    with pytest.raises(ValueError, match="Choose"):
        pool.begin(scope={"profile": "all"})


def test_failed_provider_login_keeps_existing_saved_login(pool):
    pool.volume().files[AUTH_FILE] = b"old-session"
    attempt = pool.begin()["attempt"]
    pool.hold(attempt["id"]).fail()
    assert pool.volume().files[AUTH_FILE] == b"old-session"
    assert pool.status()["profiles"][0]["attempt"]["status"] == "failed"


def test_ambiguous_upload_remains_reserved_until_saved_digest_is_confirmed(pool):
    attempt = pool.begin()["attempt"]
    volume = pool.volume()
    volume.upload_error = True
    assert not pool.hold(attempt["id"]).publish(AUTH, "alice@example.test")
    row = pool.status()["profiles"][0]
    assert row["state"] == "login"
    assert row["attempt"]["status"] == "unknown"
    with pytest.raises(ValueError, match="unavailable"):
        pool.begin()
    volume.files[AUTH_FILE] = AUTH  # The upload completed, but its response was lost.
    row = pool.status()["profiles"][0]
    assert row["attempt"]["status"] == "succeeded"
    assert row["state"] == "available"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://attacker.test/device", "https://x@auth.openai.com/device"])
def test_untrusted_device_urls_are_not_published(pool, url):
    attempt = pool.begin()["attempt"]
    with pytest.raises(ValueError, match="URL"):
        pool.hold(attempt["id"]).device(url, "1234")


def test_default_and_explicit_active_profile_resume_the_same_attempt(pool):
    attempt = pool.begin()["attempt"]
    resumed = pool.begin(scope={"profile": "one"})["attempt"]
    assert resumed["id"] == attempt["id"]
    assert pool.hold(attempt["id"], scope={"profile": "one"}).cancel()["status"] == "cancelled"


def test_status_poll_and_cancel_do_not_need_provider_or_volume_access(pool, monkeypatch):
    attempt = pool.begin()["attempt"]

    def offline(*args, **kwargs):
        raise OSError("Modal temporarily unavailable")

    monkeypatch.setattr(pool.backend, "open_volume", offline)
    assert pool.hold(attempt["id"]).poll()["status"] == "starting"
    assert pool.hold(attempt["id"]).cancel()["status"] == "cancelled"
