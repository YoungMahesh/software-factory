"""The Quota Refresher hold through the Profile Pool interface, once per provider."""

from dataclasses import replace

import modal
import pytest

from profile_pool_support import FINISHED, RUNNING
from sandbox.profile_pool import PoolError, ProfilePool, ProfileUnavailable, SavedLoginMissing, SavedLoginUnreadable

NEW = b"rotated-credentials"


def auth_file(pool):
    return pool.pool.adapter.auth_file


def seeded(pool, content=b"original"):
    volume = pool.volume("B")
    volume.files[auth_file(pool)] = content
    return volume


def test_hold_excludes_login_and_writes_rotated_credentials_back(pool):
    volume = seeded(pool)
    with pool.pool.refresher_hold() as hold:
        assert hold.files[auth_file(pool)] == b"original"
        with pytest.raises(ValueError, match="unavailable"):
            pool.begin("B")
        assert pool.status()["profiles"][1]["state"] == "quota refresher"
        hold.rotate({auth_file(pool): NEW})
    assert volume.files[auth_file(pool)] == NEW
    assert pool.status()["profiles"][1]["state"] == "available"
    assert pool.begin("B")["attempt"]["id"]


def test_unchanged_credentials_are_never_rewritten(pool):
    volume = seeded(pool)
    volume.upload_error = True  # any write would fail
    with pool.pool.refresher_hold() as hold:
        hold.rotate({auth_file(pool): b"original"})
    assert volume.files[auth_file(pool)] == b"original"


def test_a_late_hold_cannot_write_back_over_a_successor_login(pool):
    volume = seeded(pool)
    with pytest.raises(ProfileUnavailable, match="reservation changed"):
        with pool.pool.refresher_hold() as hold:
            pool.backend.advance(minutes=13)  # the 12 minute lease ran out
            pool.begin("B")
            hold.rotate({auth_file(pool): b"late"})
    assert volume.files[auth_file(pool)] == b"original"
    assert pool.status()["profiles"][1]["state"] == "login"


def test_an_uncertain_save_keeps_b_reserved_until_the_saved_digest_is_confirmed(pool):
    volume = seeded(pool)
    volume.upload_error = True
    with pytest.raises(ProfileUnavailable, match="not written back"):
        with pool.pool.refresher_hold() as hold:
            hold.rotate({auth_file(pool): NEW})
    with pytest.raises(ValueError, match="unavailable"):
        pool.begin("B")
    volume.files[auth_file(pool)] = NEW  # the upload completed, but its response was lost
    assert pool.status()["profiles"][1]["state"] == "available"
    assert pool.begin("B")["attempt"]["id"]


def test_a_body_error_wins_over_a_rejected_write_back(pool):
    """Intentional change: Codex used to replace the body's error with the write-back's."""
    volume = seeded(pool)
    volume.upload_error = True
    with pytest.raises(RuntimeError, match="quota fetch failed"):
        with pool.pool.refresher_hold() as hold:
            hold.rotate({auth_file(pool): NEW})
            raise RuntimeError("quota fetch failed")


def test_rotated_credentials_are_written_back_even_when_the_body_fails(pool):
    volume = seeded(pool)
    with pytest.raises(RuntimeError, match="quota fetch failed"):
        with pool.pool.refresher_hold() as hold:
            hold.rotate({auth_file(pool): NEW})
            raise RuntimeError("quota fetch failed")
    assert volume.files[auth_file(pool)] == NEW
    assert pool.status()["profiles"][1]["state"] == "available"


def test_write_back_and_release_use_the_scope_the_hold_was_claimed_in(pool):
    """Intentional change: Claude re-resolved the active Modal Profile instead of the claimed one."""
    volume = seeded(pool)
    with pool.pool.refresher_hold() as hold:
        pool.backend.active = "two"  # the default Modal Profile changes while the hold is open
        hold.rotate({auth_file(pool): NEW})
    assert volume.files[auth_file(pool)] == NEW
    assert pool.status({"profile": "one"})["profiles"][1]["state"] == "available"


def test_the_refresher_volume_is_named_after_the_refresher_label(pool):
    """Intentional change: Claude hardcoded the "-b" suffix."""
    adapter = replace(pool.pool.adapter, labels=("A", "Z", "C"), refresher_label="Z")
    variant = ProfilePool(pool.store, adapter, pool.backend)
    variant.status({})
    pool.backend.volumes[("one", "dev", f"{pool.prefix}-z")].files[adapter.auth_file] = b"from-z"
    with variant.refresher_hold() as hold:
        assert hold.files[adapter.auth_file] == b"from-z"


def test_a_refused_claim_reports_the_real_reason(pool, monkeypatch):
    """Intentional change: Codex reported every refusal as "active or unknown owner"."""
    seeded(pool)
    monkeypatch.delenv(pool.pool.adapter.prefix_env)
    with pytest.raises(ValueError, match="is not configured") as unconfigured:
        with pool.pool.refresher_hold():
            pytest.fail("held an unconfigured pool")
    assert "active or unknown owner" not in str(unconfigured.value)
    monkeypatch.setenv(pool.pool.adapter.prefix_env, pool.prefix)
    pool.begin("B")
    with pytest.raises(ProfileUnavailable, match="unavailable: active or unknown owner, or login in progress"):
        with pool.pool.refresher_hold():
            pytest.fail("held a Profile that is being logged in")


def test_a_sandbox_that_appeared_after_the_claim_blocks_the_hold(pool):
    volume = seeded(pool)
    pool.write_owner(volume, {"name": "ghost", "app": "repo", "id": None})
    pool.backend.sandboxes["ghost"] = FINISHED
    pool.backend.script = [FINISHED, RUNNING]  # free when claimed, running by the time B is read
    with pytest.raises(ProfileUnavailable, match="owner"):
        with pool.pool.refresher_hold():
            pytest.fail("held a Profile with an active sandbox owner")
    assert pool.status()["profiles"][1]["state"] == "available"


def test_a_volume_from_another_workspace_blocks_the_hold(pool):
    volume = seeded(pool)
    hydrations = []

    def swap(vol):
        hydrations.append(vol)
        if len(hydrations) > 1:  # the claim inspected it once; the hold re-opens it
            vol.object_id = "another-workspace"

    volume.on_hydrate = swap
    with pytest.raises(ProfileUnavailable, match="different Modal workspace"):
        with pool.pool.refresher_hold():
            pytest.fail("held a volume from another workspace")


def test_a_profile_without_a_saved_login_cannot_be_held_and_is_released(pool):
    pool.volume("B")
    with pytest.raises(SavedLoginMissing, match="saved login could not be read"):
        with pool.pool.refresher_hold():
            pytest.fail("held a Profile with no saved login")
    assert pool.status()["profiles"][1]["state"] == "available"


def test_a_read_failure_is_reported_apart_from_a_missing_login(pool):
    volume = seeded(pool)
    real_read = volume.read_file

    def read(path, *args, **kwargs):
        if path == auth_file(pool):
            raise modal.exception.Error("volume busy")
        return real_read(path, *args, **kwargs)

    volume.read_file = read
    with pytest.raises(SavedLoginUnreadable) as failure:
        with pool.pool.refresher_hold():
            pytest.fail("held an unreadable Profile")
    assert not isinstance(failure.value, SavedLoginMissing)
    assert isinstance(failure.value, PoolError)


def test_claude_config_is_read_when_present_and_never_rewritten(claude_pool):
    pool = claude_pool
    adapter = pool.pool.adapter
    volume = seeded(pool)
    volume.files[adapter.config_file] = b"config"
    with pool.pool.refresher_hold() as hold:
        assert hold.files == {adapter.auth_file: b"original", adapter.config_file: b"config"}
        hold.rotate({adapter.auth_file: NEW})
    assert volume.files == {**volume.files, adapter.auth_file: NEW, adapter.config_file: b"config"}


def test_claude_hold_works_without_a_config_file(claude_pool):
    seeded(claude_pool)
    with claude_pool.pool.refresher_hold() as hold:
        assert hold.files == {claude_pool.pool.adapter.auth_file: b"original"}
