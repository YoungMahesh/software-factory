"""Sign-in Pool prefixes (ADR 0130, decision 9): on by default, imported once, locked once a Sign-in exists."""

import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from host_config_support import reopen
from sandbox.apps._store import set_default_store
from sandbox.host_config import Rejected, Unavailable, _pool_prefix, pool_prefix
from sandbox.host_config._pool_prefix import DEFAULT_PREFIXES, LOCKED
from sandbox.host_config._transfer import exportable_keys
from sandbox.web import create_app


@pytest.fixture
def host(monkeypatch, config):
    monkeypatch.setenv("FACTORY_BACKEND_LOCAL", "1")
    set_default_store(config.store)
    yield config
    set_default_store(None)


@pytest.fixture
def existing(monkeypatch):
    """Whether a Sign-in exists under the pool's current prefix, and every question asked."""
    state = SimpleNamespace(answer=False, asked=[], error=None)

    def exists(provider, prefix):
        state.asked.append((provider, prefix))
        if state.error:
            raise state.error
        return state.answer

    monkeypatch.setattr(_pool_prefix, "sign_in_exists", exists)
    return state


def test_a_fresh_install_has_a_default_prefix_for_each_provider(host):
    assert pool_prefix("codex") == DEFAULT_PREFIXES["codex"] == "factory-codex"
    assert pool_prefix("claude") == DEFAULT_PREFIXES["claude"] == "factory-claude"
    view = host.view("codex_pool_prefix")
    assert (view["value"], view["source"], view["section"]) == ("factory-codex", "default", "providers")


def test_an_existing_installs_prefix_is_imported_exactly_and_never_replaced_by_the_default(host, monkeypatch):
    monkeypatch.setenv("CODEX_PROFILE_VOLUME_PREFIX", "our_codex.profiles")
    assert pool_prefix("codex") == "our_codex.profiles"
    monkeypatch.delenv("CODEX_PROFILE_VOLUME_PREFIX")
    assert reopen(host).resolve("codex_pool_prefix") == "our_codex.profiles"
    assert host.view("codex_pool_prefix")["source"] == "imported"
    assert pool_prefix("claude") == "factory-claude"


def test_a_prefix_is_a_setting_a_settings_export_never_carries(config):
    names = {key.name for key in exportable_keys(config)}
    assert not names & {"codex_pool_prefix", "claude_pool_prefix"}


@pytest.mark.parametrize("bad", ["", "   ", "has space", "slash/name", "-leading", "x" * 62, "line\nbreak"])
def test_an_unusable_prefix_is_refused_before_any_check(host, existing, bad):
    with pytest.raises(Rejected):
        host.save("codex_pool_prefix", bad)
    assert existing.asked == [] and pool_prefix("codex") == "factory-codex"


def test_the_prefix_is_editable_until_a_sign_in_exists(host, existing):
    host.save("codex_pool_prefix", "my-pool")
    assert existing.asked == [("codex", "factory-codex")]
    assert pool_prefix("codex") == "my-pool"
    assert host.remove("codex_pool_prefix") is True
    assert pool_prefix("codex") == "factory-codex"


def test_once_a_sign_in_exists_a_change_is_refused_with_a_clear_message_and_nothing_changes(host, existing):
    host.save("claude_pool_prefix", "before")
    existing.answer = True
    with pytest.raises(Rejected) as raised:
        host.save("claude_pool_prefix", "after")
    assert str(raised.value) == LOCKED and "orphan" in LOCKED
    with pytest.raises(Rejected):
        host.remove("claude_pool_prefix")
    assert reopen(host).resolve("claude_pool_prefix") == "before"


def test_saving_the_same_prefix_is_allowed_while_locked(host, existing):
    existing.answer = True
    assert host.save("codex_pool_prefix", "factory-codex")["value"] == "factory-codex"


def test_an_unreadable_modal_leaves_the_prefix_unchanged_without_leaking_the_error(host, existing):
    existing.error = Unavailable("Modal could not be asked.")
    with pytest.raises(Unavailable):
        host.save("codex_pool_prefix", "other")
    assert pool_prefix("codex") == "factory-codex"


def test_the_lock_holds_over_http_too(host, existing, monkeypatch, caplog):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "private-password")
    host.save("codex_pool_prefix", "stored-prefix")
    existing.answer = True
    with caplog.at_level(logging.DEBUG), TestClient(create_app()) as client:
        client.auth = ("operator", "private-password")
        refused = client.put("/api/host-config/codex_pool_prefix", json={"value": "secret-looking-new-prefix"})
        assert refused.status_code == 422 and refused.json()["detail"] == LOCKED
        assert "secret-looking-new-prefix" not in refused.text
        assert client.delete("/api/host-config/codex_pool_prefix").status_code == 422
        existing.answer = False
        assert client.put("/api/host-config/codex_pool_prefix", json={"value": "now-free"}).status_code == 200
    assert "secret-looking-new-prefix" not in caplog.text


# -- the check against Modal -----------------------------------------------------------------------------------------

@pytest.fixture
def modal_view(monkeypatch):
    """Two Modal Profiles; each volume's answer is scripted by the test."""
    import sandbox.profile_pool as pool
    import sandbox.profiles as profiles

    view = SimpleNamespace(answers={}, error=None)
    monkeypatch.setattr(profiles, "load_profiles_config", lambda: {"a": {"environment": "dev"}, "b": {}})
    monkeypatch.setattr(profiles, "get_client_for_profile", lambda name: name)

    def inspect(adapter, backend, prefix, client, **options):
        assert options["create"] is False  # looking must never create a Sign-in volume
        if view.error:
            raise view.error
        return [SimpleNamespace(saved_login=False, state=view.answers.get(client, "not created"))]

    monkeypatch.setattr(pool, "inspect_profiles", inspect)
    return view


def test_no_modal_profile_means_no_sign_in(monkeypatch):
    import sandbox.profiles as profiles
    monkeypatch.setattr(profiles, "load_profiles_config", lambda: {})
    assert _pool_prefix.sign_in_exists("codex", "factory-codex") is False


def test_empty_volumes_leave_the_prefix_editable(modal_view):
    modal_view.answers = {"a": "available", "b": "not created"}
    assert _pool_prefix.sign_in_exists("claude", "factory-claude") is False


@pytest.mark.parametrize("state", ["in use", "reserving", "unknown", "stale"])
def test_a_claim_in_any_modal_profile_counts_as_in_use(modal_view, state):
    modal_view.answers = {"b": state}
    assert _pool_prefix.sign_in_exists("codex", "factory-codex") is True


def test_a_saved_login_counts(monkeypatch):
    import sandbox.profile_pool as pool
    import sandbox.profiles as profiles
    monkeypatch.setattr(profiles, "load_profiles_config", lambda: {"a": {}})
    monkeypatch.setattr(profiles, "get_client_for_profile", lambda name: name)
    monkeypatch.setattr(pool, "inspect_profiles", lambda *a, **k: [SimpleNamespace(saved_login=True, state="available")])
    assert _pool_prefix.sign_in_exists("codex", "factory-codex") is True


def test_a_failed_read_is_unknown_and_never_repeats_the_error(modal_view):
    modal_view.error = RuntimeError("token-id ak-123 rejected")
    with pytest.raises(Unavailable) as raised:
        _pool_prefix.sign_in_exists("codex", "factory-codex")
    assert "ak-123" not in str(raised.value)
