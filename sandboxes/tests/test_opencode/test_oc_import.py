"""One-time import of the legacy OPENCODE_GO_API_KEY: once, offline, and never restored after removal."""

import pytest

from opencode_support import KEY, OTHER
from sandbox.apps._store import FactoryStateStore
from sandbox.opencode import SignInService


def reopen(service):
    return SignInService(FactoryStateStore(service.store.root_dir))


def test_the_environment_key_is_imported_unchecked_without_any_network_call(tmp_path, monkeypatch, usage):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", f" {KEY}\n")
    # No fetch is injected: the default endpoint call would trip the suite-wide unmocked-HTTP guard.
    service = SignInService(FactoryStateStore(tmp_path))
    sign_in = service.view()["sign_in"]
    assert sign_in["status"] == "unchecked" and sign_in["imported"] is True
    assert sign_in["key_hint"] == "…abcd" and sign_in["checked_at"] is None and sign_in["detail"] is None
    assert service.export() == KEY
    assert usage.calls == []


def test_the_import_happens_once_and_the_store_stays_authoritative(service, monkeypatch):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)
    first = service.view()
    monkeypatch.setenv("OPENCODE_GO_API_KEY", OTHER)
    assert reopen(service).view() == first and reopen(service).export() == KEY


def test_a_removed_sign_in_is_not_restored_by_a_later_read_even_with_the_variable_set(service, monkeypatch):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)
    assert service.export() == KEY
    assert service.remove() is True
    for later in (service, reopen(service), reopen(service)):
        assert later.view() == {"sign_in": None} and later.export() is None


def test_removal_before_any_read_still_blocks_a_second_import(service, monkeypatch):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)
    assert service.remove() is True  # the first touch of the store imports, then removes
    assert reopen(service).export() is None


@pytest.mark.parametrize("raw", ["", "   \n"])
def test_an_empty_variable_imports_nothing_and_a_later_value_is_not_picked_up(service, monkeypatch, raw):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", raw)
    assert service.view() == {"sign_in": None}
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)
    assert reopen(service).export() is None


def test_an_imported_key_can_be_checked_and_stays_marked_imported(service, usage, monkeypatch):
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)
    checked = service.check()["sign_in"]
    assert usage.calls == [KEY]
    assert checked["status"] == "signed_in" and checked["imported"] is True and checked["checked_at"]
