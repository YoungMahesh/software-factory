"""Sandbox Claims through the Profile Pool interface, once per provider: grant, bind, give back, refresh, status."""

from datetime import datetime, timedelta, timezone
import json

import pytest

from profile_pool_support import ABSENT, FINISHED, MISMATCHED, OWNER, RUNNING, UNKNOWN
from sandbox.profile_pool import RESERVATION_GRACE


def owner(name="ghost", **record):
    return {"name": name, "app": "repo", "id": None, **record}


def reserved_at(minutes_ago):
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat()


def claimed(pool, name="ghost"):
    assert pool.claim(name=name)["label"] == "A"
    return pool.volume()


# -- one pool per provider -------------------------------------------------------------------------------------
def test_status_is_one_pool_with_no_testing_scope(pool):
    view = pool.pool.status({})
    assert "testing" not in view
    assert view["volume_prefix"] == pool.prefix
    assert pool.pool.status({"testing": True}) == view  # an old caller's testing flag is ignored
    assert not any(key[2].startswith("test-") for key in pool.backend.volumes)


@pytest.mark.parametrize(("testing", "stale"), [(False, False), (True, True)])
def test_login_attempts_indexed_with_a_testing_scope_stay_current_only_for_production(pool, testing, stale):
    attempt = pool.begin("A")["attempt"]
    with pool.store._tx() as conn:
        index = pool.store._db_get_profile_attempt(conn, attempt["id"], pool.provider)
        index.scope = {**index.scope, "testing": testing}
        pool.store._db_put_profile_attempt(conn, attempt["id"], index, pool.provider)
    if stale:
        with pytest.raises(ValueError, match="no longer current"):
            pool.hold(attempt["id"]).poll()
    else:
        assert pool.hold(attempt["id"]).poll()["id"] == attempt["id"]


# -- granting a Profile ----------------------------------------------------------------------------------------
def test_claim_prefers_a_saved_login_and_records_the_launch_on_the_volume(pool):
    adapter = pool.pool.adapter
    pool.volume("C").files[adapter.auth_file] = b"saved"
    selected = pool.claim(name="repo-123")
    assert selected == {"label": "C", "prefix": pool.prefix, "environment": "dev", "volume_id": pool.volume("C").object_id}
    record = json.loads(pool.volume("C").files[OWNER])
    assert (record["name"], record["app"], record["id"]) == ("repo-123", "repo", None)
    assert record["reserved_at"]


def test_claim_never_uses_the_quota_refresher_profile(pool):
    pool.volume("B").files[pool.pool.adapter.auth_file] = b"saved"
    assert pool.claim(name="a")["label"] == "A"
    assert pool.claim(name="c")["label"] == "C"
    assert pool.claim(name="none") is None
    assert OWNER not in pool.volume("B").files


def test_claim_refuses_a_pool_whose_prefix_differs_from_the_backend_configuration(pool):
    with pytest.raises(ValueError, match="prefix differs"):
        pool.pool.claim_for_sandbox({}, name="x", app="repo", expected_prefix="other-pool")


def test_only_sandbox_profiles_can_be_mounted(pool):
    profile = type("Profile", (), {"label": "B", "volume": object()})()
    with pytest.raises(ValueError, match="reserved"):
        pool.pool.adapter.attach(profile, {}, {}, {"instance_name": "new"})


def test_claim_obeys_login_holds(pool):
    pool.begin("A")
    pool.begin("C")
    assert pool.claim(name="new") is None
    pool.hold(pool.status()["profiles"][0]["attempt"]["id"], "A").cancel()
    assert pool.claim(name="new")["label"] == "A"
    with pytest.raises(ValueError, match="unavailable"):
        pool.begin("A")


# -- binding ---------------------------------------------------------------------------------------------------
def test_bind_records_the_created_sandbox_id(pool):
    volume = claimed(pool)
    assert pool.pool.bind_sandbox({}, label="A", name="ghost", app="repo", sandbox_id="sb-1")
    assert json.loads(volume.files[OWNER]) == {"name": "ghost", "app": "repo", "id": "sb-1"}


def test_bind_never_overwrites_another_launchs_claim(pool):
    volume = claimed(pool, "first")
    assert not pool.pool.bind_sandbox({}, label="A", name="second", app="repo", sandbox_id="sb-2")
    assert json.loads(volume.files[OWNER])["name"] == "first"


def test_bind_restores_a_claim_that_was_cleared_while_the_sandbox_was_starting(pool):
    volume = claimed(pool)
    del volume.files[OWNER]
    assert pool.pool.bind_sandbox({}, label="A", name="ghost", app="repo", sandbox_id="sb-1")
    assert json.loads(volume.files[OWNER])["id"] == "sb-1"


def test_bind_is_limited_to_sandbox_profiles(pool):
    with pytest.raises(ValueError, match="A and C"):
        pool.pool.bind_sandbox({}, label="B", name="x", app="repo", sandbox_id="sb")


# -- giving back a failed launch ---------------------------------------------------------------------------------
def release(pool, name="ghost"):
    return pool.pool.release_failed_launch({}, label="A", name=name)


def test_failed_launch_frees_its_brand_new_reservation_at_once(pool):
    volume = claimed(pool)
    pool.backend.sandboxes["ghost"] = ABSENT
    assert release(pool) == "cleared"
    assert OWNER not in volume.files
    assert pool.status()["profiles"][0]["state"] == "available"


def test_rollback_ignores_clock_skew_that_stamps_the_reservation_in_the_future(pool):
    volume = pool.volume()
    pool.write_owner(volume, owner(reserved_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()))
    pool.backend.sandboxes["ghost"] = ABSENT
    assert release(pool) == "cleared"
    assert OWNER not in volume.files


def test_rollback_keeps_the_claim_when_the_sandbox_was_created_anyway(pool):
    volume = claimed(pool)  # default liveness: running
    assert release(pool) == "in_use"
    assert OWNER in volume.files


def test_rollback_never_touches_another_launchs_claim(pool):
    volume = claimed(pool, "someone-elses-sandbox")
    pool.backend.lookups.clear()
    assert release(pool, "repo-1") == "unknown"
    assert pool.backend.lookups == []
    assert OWNER in volume.files


@pytest.mark.parametrize("liveness", [UNKNOWN, MISMATCHED])
def test_rollback_keeps_the_claim_when_the_sandbox_cannot_be_verified(pool, liveness):
    volume = claimed(pool)
    pool.backend.sandboxes["ghost"] = liveness
    assert release(pool) == "unknown"
    assert OWNER in volume.files


def test_rollback_of_a_profile_nobody_claimed_changes_nothing(pool):
    volume = pool.volume()
    assert release(pool) == "free"
    assert OWNER not in volume.files


# -- operator refresh --------------------------------------------------------------------------------------------
def refresh(pool, label="A"):
    return pool.pool.refresh_claim({}, label)


def test_refresh_keeps_claim_while_owner_sandbox_runs(pool):
    volume = claimed(pool)
    assert refresh(pool) == {"label": "A", "result": "in_use", "owner": "ghost"}
    assert json.loads(volume.files[OWNER])["name"] == "ghost"
    assert pool.backend.lookups[-1] == ("ghost", "one", "dev", pool.pool.adapter.attempt_tag)


def test_refresh_clears_claim_when_owner_sandbox_has_terminated(pool):
    volume = claimed(pool)
    pool.backend.sandboxes["ghost"] = FINISHED
    assert refresh(pool) == {"label": "A", "result": "cleared", "owner": "ghost"}
    assert OWNER not in volume.files
    assert pool.status()["profiles"][0]["state"] == "available"


def test_refresh_keeps_fresh_reservation_whose_sandbox_is_not_created_yet(pool):
    volume = claimed(pool)
    pool.backend.sandboxes["ghost"] = ABSENT
    assert refresh(pool) == {"label": "A", "result": "reserving", "owner": "ghost"}
    assert OWNER in volume.files


@pytest.mark.parametrize("record", [
    owner(reserved_at=reserved_at(120)),
    owner(),  # a legacy record without a reservation stamp
    owner(id="sb-gone", reserved_at=reserved_at(1)),  # an ID that no longer resolves is never "still creating"
], ids=["outlived-the-grace-window", "legacy-without-stamp", "recorded-id-no-longer-exists"])
def test_refresh_clears_a_claim_nothing_is_left_to_wait_for(pool, record):
    volume = pool.volume()
    pool.write_owner(volume, record)
    pool.backend.sandboxes["ghost"] = ABSENT
    assert refresh(pool) == {"label": "A", "result": "cleared", "owner": "ghost"}
    assert OWNER not in volume.files


@pytest.mark.parametrize("liveness", [MISMATCHED, UNKNOWN])
def test_refresh_keeps_a_claim_it_cannot_verify(pool, liveness):
    volume = pool.volume()
    pool.write_owner(volume, owner())
    pool.backend.sandboxes["ghost"] = liveness
    assert refresh(pool) == {"label": "A", "result": "unknown", "owner": "ghost"}
    assert OWNER in volume.files


def test_refresh_reports_free_profile_without_touching_volume(pool):
    volume = pool.volume()
    assert refresh(pool) == {"label": "A", "result": "free", "owner": None}
    assert pool.backend.lookups == []
    assert OWNER not in volume.files


def test_refresh_is_limited_to_sandbox_profiles_a_and_c(pool):
    pool.volume("B")
    with pytest.raises(ValueError, match="A and C"):
        refresh(pool, "B")


def test_refresh_waits_for_an_active_login_on_the_same_profile(pool):
    pool.begin("C")
    with pytest.raises(ValueError, match="in progress"):
        refresh(pool, "C")


@pytest.mark.parametrize(
    "age, result",
    [(4, "reserving"), (6, "cleared")],
    ids=["inside-the-five-minute-grace", "past-the-five-minute-grace"],
)
def test_refresh_protects_a_missing_sandbox_reservation_for_five_minutes(pool, age, result):
    assert RESERVATION_GRACE == timedelta(minutes=5)
    volume = pool.volume()
    pool.write_owner(volume, owner(reserved_at=reserved_at(age)))
    pool.backend.sandboxes["ghost"] = ABSENT
    assert refresh(pool)["result"] == result
    assert (OWNER in volume.files) == (result == "reserving")


def test_refresh_recovers_a_claim_with_an_invalid_sandbox_id(pool):
    volume = pool.volume("C")
    pool.write_owner(volume, owner("fixture-ea49de36", id="sb-unit-test"))
    pool.backend.sandboxes["fixture-ea49de36"] = ABSENT  # the backend resolves a malformed ID by name, then finds nothing
    row = pool.status()["profiles"][2]
    assert (row["state"], row["owner"]) == ("stale", "fixture-ea49de36")
    assert refresh(pool, "C") == {"label": "C", "result": "cleared", "owner": "fixture-ea49de36"}
    assert OWNER not in volume.files
    assert pool.status()["profiles"][2]["state"] == "available"


# -- status ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("record, state", [
    (owner(minutes_ago=1), "reserving"),
    (owner(minutes_ago=4), "reserving"),
    (owner(minutes_ago=6), "stale"),
    (owner(), "stale"),
    (owner(id="sb-gone", minutes_ago=1), "stale"),
    (owner(minutes_ago=-10), "reserving"),
], ids=["new", "just-inside-grace", "just-past-grace", "legacy-without-stamp", "recorded-id-no-longer-exists",
        "stamped-in-the-future-by-clock-skew"])
def test_a_claim_whose_sandbox_is_missing_is_reserving_or_stale(pool, record, state):
    record = dict(record)
    if "minutes_ago" in record:
        record["reserved_at"] = reserved_at(record.pop("minutes_ago"))
    pool.write_owner(pool.volume(), record)
    pool.backend.sandboxes["ghost"] = ABSENT
    row = pool.status()["profiles"][0]
    assert (row["state"], row["owner"]) == (state, "ghost")


def test_an_unverifiable_sandbox_stays_unknown_not_stale(pool):
    pool.write_owner(pool.volume(), owner(reserved_at=reserved_at(60)))
    pool.backend.sandboxes["ghost"] = UNKNOWN
    assert pool.status()["profiles"][0]["state"] == "unknown"


def test_status_shows_how_long_a_reserving_claim_is_protected(pool):
    volume = pool.volume()
    stamp = datetime.now(timezone.utc) - timedelta(minutes=2)
    pool.write_owner(volume, owner(reserved_at=stamp.isoformat()))
    pool.backend.sandboxes["ghost"] = ABSENT
    row = pool.status()["profiles"][0]
    assert (row["state"], row["owner"]) == ("reserving", "ghost")
    assert datetime.fromisoformat(row["clearable_at"]) == stamp + RESERVATION_GRACE
    assert pool.status()["profiles"][1]["clearable_at"] is None


def test_a_stuck_claim_is_visible_and_recoverable_from_the_dashboard(pool):
    """The state a failed launch used to leave behind: seen as reserving, then stale, then cleared by refresh."""
    volume = pool.volume()
    stamp = datetime.now(timezone.utc) - timedelta(minutes=2)
    pool.write_owner(volume, owner(reserved_at=stamp.isoformat()))
    pool.backend.sandboxes["ghost"] = ABSENT
    assert pool.claim(name="next")["label"] == "C"
    assert refresh(pool)["result"] == "reserving"
    assert OWNER in volume.files

    pool.write_owner(volume, owner(reserved_at=(stamp - timedelta(minutes=10)).isoformat()))
    row = pool.status()["profiles"][0]
    assert (row["state"], row["owner"], row["clearable_at"]) == ("stale", "ghost", None)
    assert refresh(pool) == {"label": "A", "result": "cleared", "owner": "ghost"}
    assert pool.status()["profiles"][0]["state"] == "available"


def test_an_empty_created_volume_is_available_without_a_saved_login(pool):
    profiles = pool.status()["profiles"]
    assert all(row["state"] == "available" and not row["saved_login"] for row in profiles)
    assert [row["role"] for row in profiles] == ["sandbox", "quota refresher", "sandbox"]
