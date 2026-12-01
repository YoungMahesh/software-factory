"""Verify-then-save, re-check transitions, removal, and key confidentiality through the public service."""

import json
import logging
from pathlib import Path

import pytest

from opencode_support import KEY, OTHER
from sandbox.opencode import InvalidKey, KeyRejected, SignInService, SubscriptionRequired, Unavailable
from sandbox.opencode import _state
from sandbox.opencode._models import NO_SUBSCRIPTION, REJECTED, State


def test_adding_a_key_verifies_it_then_saves_a_signed_in_view(service, usage):
    assert service.view() == {"sign_in": None} and service.export() is None
    view = service.set_key(f"  {KEY}  ")
    assert usage.calls == [KEY]  # stripped before verification
    sign_in = view["sign_in"]
    assert sign_in["status"] == "signed_in" and sign_in["key_hint"] == "…abcd"
    assert sign_in["imported"] is False and sign_in["detail"] is None
    assert sign_in["checked_at"].endswith("Z") and sign_in["updated_at"].endswith("Z")
    assert set(sign_in) == {"status", "key_hint", "imported", "checked_at", "detail", "updated_at"}
    assert service.view() == view and service.export() == KEY


@pytest.mark.parametrize("failure", [KeyRejected("x"), SubscriptionRequired("x"), Unavailable("x")])
def test_a_failed_replacement_leaves_the_old_key_and_status_untouched(service, usage, failure):
    before = service.set_key(KEY)
    usage.outcome = failure
    with pytest.raises(type(failure)):
        service.set_key(OTHER)
    assert service.export() == KEY and service.view() == before


def test_a_successful_replacement_swaps_the_key_and_clears_the_imported_flag(service, usage, monkeypatch):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "env-key-0000000000")
    assert service.view()["sign_in"]["imported"] is True
    view = service.set_key(OTHER)
    assert view["sign_in"]["imported"] is False and view["sign_in"]["key_hint"] == "…wxyz"
    assert service.export() == OTHER and usage.calls == [OTHER]


@pytest.mark.parametrize("bad", ["", "   ", "x" * 513, "two words", "tab\tkey", "ünï-key-0000000", None])
def test_impossible_keys_are_refused_before_any_verification(service, usage, bad):
    with pytest.raises(InvalidKey, match="1 to 512 printable characters"):
        service.set_key(bad)
    assert usage.calls == [] and service.export() is None


def test_a_512_character_key_is_accepted(service, usage):
    key = "k" * 512
    assert service.set_key(key)["sign_in"]["status"] == "signed_in" and service.export() == key


def test_check_walks_the_status_transitions(service, usage):
    service.set_key(KEY)
    usage.outcome = KeyRejected("x")
    rejected = service.check()["sign_in"]
    assert (rejected["status"], rejected["detail"]) == ("sign_in_required", REJECTED)
    usage.outcome = SubscriptionRequired("x")
    unsubscribed = service.check()["sign_in"]
    assert (unsubscribed["status"], unsubscribed["detail"]) == ("sign_in_required", NO_SUBSCRIPTION)
    usage.outcome = {"usage": {}}
    healthy = service.check()["sign_in"]
    assert (healthy["status"], healthy["detail"]) == ("signed_in", None)
    assert healthy["checked_at"] and service.export() == KEY  # the key is kept in every state


def test_a_transient_failure_during_check_leaves_the_saved_status_alone(service, usage):
    service.set_key(KEY)
    usage.outcome = KeyRejected("x")
    rejected = service.check()
    usage.outcome = Unavailable("down")
    with pytest.raises(Unavailable):
        service.check()
    assert service.view() == rejected  # not marked bad, not marked good, not even re-timestamped


def test_check_without_a_sign_in_is_not_found(service, usage):
    with pytest.raises(KeyError):
        service.check()
    assert usage.calls == []


def test_a_replacement_saved_during_a_check_keeps_its_fresh_status(service, usage):
    service.set_key(KEY)
    def replace_then_reject(key):
        usage.calls.append(key)
        SignInService(service.store, lambda k: {"usage": {}}).set_key(OTHER)
        raise KeyRejected("x")
    service._fetch = replace_then_reject
    view = service.check()
    assert view["sign_in"]["status"] == "signed_in" and view["sign_in"]["key_hint"] == "…wxyz"
    assert service.export() == OTHER


def test_a_removal_during_a_check_is_not_resurrected(service, usage):
    service.set_key(KEY)
    def remove_then_pass(key):
        SignInService(service.store).remove()
        return {"usage": {}}
    service._fetch = remove_then_pass
    with pytest.raises(KeyError):
        service.check()
    assert service.export() is None


def test_remove_forgets_the_key_and_reports_whether_anything_was_removed(service, usage):
    service.set_key(KEY)
    assert service.remove() is True
    assert service.view() == {"sign_in": None} and service.export() is None
    assert service.remove() is False


def test_the_key_is_stored_privately_and_never_appears_in_views_reprs_or_logs(service, usage, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)
    texts = [json.dumps(service.view())]
    texts.append(json.dumps(service.set_key(OTHER)))
    usage.outcome = KeyRejected(f"echo {OTHER}")
    texts.append(json.dumps(service.check()))
    usage.outcome = Unavailable("down")
    with pytest.raises(Unavailable):
        service.check()
    stored = _state.read(service.store)
    texts += [repr(stored), repr(stored.sign_in), str(stored.sign_in)]
    for text in texts + [caplog.text]:
        assert KEY not in text and OTHER not in text
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(service.store.db_path) + suffix)
        if path.exists():
            assert path.stat().st_mode & 0o777 == 0o600


def test_the_record_survives_reopening_the_store(service, usage):
    service.set_key(KEY)
    reopened = SignInService(type(service.store)(service.store.root_dir), usage)
    assert reopened.export() == KEY and reopened.view() == service.view()
    assert isinstance(_state.read(reopened.store), State)


def test_short_keys_never_show_their_whole_value_in_the_hint():
    from sandbox.opencode._models import key_hint
    assert key_hint("abcd") == "…" and key_hint("abc123def456") == "…f456"
