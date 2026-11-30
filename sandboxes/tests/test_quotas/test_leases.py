"""Quota Refresher access to Codex B and Claude B: isolated copies, write-back of rotated tokens, honest failures."""

import json

import pytest

from profile_pool_support import FINISHED, RUNNING, UNKNOWN
from sandbox.quotas import _claude, _codex
from sandbox.quotas._models import QuotaError

PROVIDERS = {"codex": _codex, "claude": _claude}
OLD, NEW = b'{"tokens":{"access_token":"old"}}', b'{"tokens":{"access_token":"new"}}'


def auth(pool):
    return pool.pool.adapter.auth_file


def seed(pool, content=OLD):
    volume = pool.volume("B")
    volume.files[auth(pool)] = content
    return volume


def open_profile(pool):
    return PROVIDERS[pool.provider].open_profile(pool.store)


def rotate(pool, account, content=NEW):
    """What each provider's own tool does to B's credentials during a check."""
    if pool.provider == "codex":
        (account.home / "auth.json").write_bytes(content)
    else:
        account.latest_creds = content


@pytest.mark.parametrize("liveness", [RUNNING, UNKNOWN])
def test_b_cannot_be_refreshed_while_a_sandbox_still_owns_it(pool, liveness):
    volume = seed(pool)
    pool.write_owner(volume, {"name": "old-sandbox", "app": "repo", "id": None})
    pool.backend.sandboxes["old-sandbox"] = FINISHED
    pool.backend.script = [FINISHED, liveness]  # free when claimed, owned by the time B is read
    with pytest.raises(QuotaError, match="owner"):
        with open_profile(pool):
            pytest.fail("Profile B was yielded while attached")


def test_rotated_credentials_survive_a_failed_check(pool):
    volume = seed(pool)
    with pytest.raises(QuotaError, match="Read failed after token rotation"):
        with open_profile(pool) as account:
            rotate(pool, account)
            raise QuotaError("Read failed after token rotation")
    assert volume.files[auth(pool)] == NEW
    assert pool.status()["profiles"][1]["state"] == "available"


def test_a_rejected_write_back_is_reported_when_the_check_itself_succeeded(pool):
    seed(pool).upload_error = True
    with pytest.raises(QuotaError, match="not written back"):
        with open_profile(pool) as account:
            rotate(pool, account)


def test_a_claim_failure_reports_its_real_reason(pool, monkeypatch):
    seed(pool)
    monkeypatch.delenv(pool.pool.adapter.prefix_env)
    with pytest.raises(QuotaError, match="is not configured"):
        with open_profile(pool):
            pytest.fail("held an unconfigured pool")


def test_a_login_in_progress_blocks_the_check(pool):
    seed(pool)
    pool.begin("B")
    with pytest.raises(QuotaError, match="login in progress"):
        with open_profile(pool):
            pytest.fail("held a Profile that is being logged in")


def test_codex_b_gets_only_auth_and_no_inherited_api_key(codex_pool, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-inherit")
    seed(codex_pool)
    with open_profile(codex_pool) as account:
        assert "OPENAI_API_KEY" not in account.env
        assert list(account.home.iterdir()) == [account.home / "auth.json"]
        assert account.home.joinpath("auth.json").stat().st_mode & 0o777 == 0o600
        assert account.home.joinpath("auth.json").read_bytes() == OLD
        home = account.home
    assert not home.exists()


def test_codex_b_without_a_saved_login_cannot_be_read(codex_pool):
    codex_pool.volume("B")
    with pytest.raises(QuotaError, match="Codex B's saved login could not be read"):
        with open_profile(codex_pool):
            pytest.fail("held a Profile with no saved login")


def test_claude_b_without_a_saved_login_asks_for_a_sign_in(claude_pool):
    claude_pool.volume("B")
    with pytest.raises(QuotaError, match="Claude B is not signed in"):
        with open_profile(claude_pool):
            pytest.fail("held a Profile with no saved login")


def test_claude_b_reads_its_credentials_and_configuration(claude_pool):
    adapter = claude_pool.pool.adapter
    volume = seed(claude_pool, b'{"claudeAiOauth":{"accessToken":"old"}}')
    volume.files[adapter.config_file] = json.dumps({"hasCompletedOnboarding": True}).encode()
    with open_profile(claude_pool) as account:
        assert account.creds_bytes == b'{"claudeAiOauth":{"accessToken":"old"}}'
        assert json.loads(account.config_bytes) == {"hasCompletedOnboarding": True}
