"""GitHub access: the token is checked before it is stored, imported once, and never shown; the org is a plain setting."""

import json
import logging

import pytest

from github_support import EVERY_TOKEN, OTHER_TOKEN, TOKEN, FakeGitHub
from host_config_support import reopen
from sandbox.host_config import Rejected, Unavailable, _github_verify


@pytest.fixture
def github(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(_github_verify, "request_user", fake)
    return fake


# -- the check itself --------------------------------------------------------------------------------------------
def test_an_accepted_token_passes_with_exactly_one_read_only_request(github):
    _github_verify.verify_github_token(TOKEN)
    assert github.calls == [TOKEN]
    assert _github_verify.VERIFY_URL == "https://api.github.com/user"


@pytest.mark.parametrize("status, outcome", [(401, Rejected), (403, Unavailable), (429, Unavailable), (500, Unavailable), (404, Unavailable)])
def test_each_github_answer_maps_to_a_fixed_outcome(github, status, outcome):
    github.status = status
    with pytest.raises(outcome) as failure:
        _github_verify.verify_github_token(TOKEN)
    assert TOKEN not in str(failure.value)


def test_a_network_failure_is_unavailable_and_its_text_never_surfaces(github, caplog):
    caplog.set_level(logging.DEBUG)
    github.error = OSError(f"connection reset while sending Bearer {TOKEN}")
    with pytest.raises(Unavailable) as failure:
        _github_verify.verify_github_token(TOKEN)
    assert TOKEN not in str(failure.value) and failure.value.__cause__ is None
    assert TOKEN not in caplog.text and "OSError" in caplog.text


# -- saving ------------------------------------------------------------------------------------------------------
def test_a_rejected_or_unreachable_check_stores_nothing_and_keeps_the_old_token(config, github):
    config.save("gh_token", TOKEN)
    for status, outcome in ((401, Rejected), (503, Unavailable)):
        github.status = status
        with pytest.raises(outcome):
            config.save("gh_token", OTHER_TOKEN)
    assert github.calls == [TOKEN, OTHER_TOKEN, OTHER_TOKEN]
    assert reopen(config).resolve("gh_token") == TOKEN and config.view("gh_token")["hint"] == "…0001"


def test_nothing_is_stored_when_the_first_check_fails(config, github):
    github.status = 401
    with pytest.raises(Rejected):
        config.save("gh_token", TOKEN)
    assert config.resolve("gh_token") is None and config.view("gh_token")["configured"] is False


def test_a_saved_token_is_viewed_only_as_a_hint(config, github):
    saved = config.save("gh_token", f"  {TOKEN}\n")
    assert saved["hint"] == "…0001" and saved["secret"] is True and saved["source"] == "saved" and "value" not in saved
    everything = json.dumps([saved, config.view_all()])
    assert not any(token in everything or token[:-4] in everything for token in EVERY_TOKEN)


def test_a_token_with_whitespace_is_refused_before_any_request(config, github):
    for bad in ("ghp_one two", "", "ghp_\x00nul"):
        with pytest.raises(Rejected):
            config.save("gh_token", bad)
    assert github.calls == []


def test_the_organization_is_a_setting_checked_for_shape_only(config, github):
    assert config.save("gh_org_name", " Acme-Labs ")["value"] == "Acme-Labs"
    for bad in ("-acme", "acme labs", "a" * 40, "acme/repo", "ac_me"):
        with pytest.raises(Rejected):
            config.save("gh_org_name", bad)
    assert github.calls == [] and config.view("gh_org_name")["secret"] is False and config.view("gh_org_name")["exportable"] is True


# -- import once -------------------------------------------------------------------------------------------------
def test_the_environment_is_imported_once_without_a_network_call_and_a_removal_sticks(config, github, monkeypatch):
    monkeypatch.setenv("GH_TOKEN", TOKEN)
    monkeypatch.setenv("GH_ORG_NAME", "acme")
    assert config.resolve("gh_token") == TOKEN and config.resolve("gh_org_name") == "acme"
    assert github.calls == [] and config.view("gh_token")["source"] == "imported"
    config.remove("gh_token")
    config.remove("gh_org_name")
    assert config.resolve("gh_token") is None and config.resolve("gh_org_name") is None
    assert reopen(config).resolve("gh_token") is None


def test_a_saved_token_beats_a_later_environment_value(config, github, monkeypatch):
    config.save("gh_token", TOKEN)
    monkeypatch.setenv("GH_TOKEN", OTHER_TOKEN)
    assert config.resolve("gh_token") == TOKEN


def test_github_aliases_are_imported_when_the_primary_variable_is_unset(config, github, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", TOKEN)
    monkeypatch.setenv("GH_ORG", "acme")
    assert config.resolve("gh_token") == TOKEN and config.resolve("gh_org_name") == "acme"


def test_an_invalid_environment_token_is_ignored_with_a_log_that_names_no_value(config, github, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("GH_TOKEN", "ghp has a space")
    assert config.resolve("gh_token") is None and "ghp has a space" not in caplog.text and "GH_TOKEN" in caplog.text


def test_the_read_only_check_uses_the_shared_seam_and_returns_githubs_status(monkeypatch):
    from github_transport_support import ScriptedTransport, json_response, redirect_response
    from sandbox.github import GitHubClient

    transport = ScriptedTransport(
        json_response({"login": "acme"}, status=401),
        redirect_response("https://evil.example/steal"),
    )
    monkeypatch.setattr(
        _github_verify,
        "GitHubClient",
        lambda *args, **kwargs: GitHubClient(*args, transport=transport, **kwargs),
    )
    assert _github_verify.request_user(TOKEN) == 401
    assert _github_verify.request_user(TOKEN) == 302
    assert transport.requests[0].headers["Authorization"] == f"Bearer {TOKEN}"
    assert transport.requests[0].headers["User-Agent"] == "software-factory-control-plane"
    assert len(transport.requests) == 2
