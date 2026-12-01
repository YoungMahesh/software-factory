"""Authenticated routes: status codes, no-store caching, and key confidentiality over HTTP."""

import pytest
from fastapi.testclient import TestClient

from opencode_support import KEY, OTHER
from sandbox.apps._store import set_default_store
from sandbox.opencode import KeyRejected, SubscriptionRequired, Unavailable
from sandbox.opencode import _usage
from sandbox.web import create_app

URL = "/api/opencode-admin"


@pytest.fixture
def client(service, usage, monkeypatch):
    set_default_store(service.store)
    monkeypatch.setattr(_usage, "fetch_usage", usage)  # the service resolves the seam at call time
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "private-password")
    monkeypatch.delenv("FACTORY_MAINTENANCE_TRACKING", raising=False)
    with TestClient(create_app()) as client:
        client.auth = ("operator", "private-password")
        client.service = service
        yield client
    set_default_store(None)


def no_store(response):
    assert response.headers["cache-control"] == "no-store"
    return response


def test_every_route_requires_basic_auth(client):
    client.auth = None
    for method, path in (("get", ""), ("put", ""), ("post", "/check"), ("delete", "")):
        kwargs = {"json": {"key": KEY}} if method == "put" else {}
        assert getattr(client, method)(URL + path, **kwargs).status_code == 401
    assert client.service.export() is None  # unauthenticated calls changed nothing


def test_status_is_empty_then_shows_the_redacted_sign_in(client):
    empty = no_store(client.get(URL))
    assert empty.status_code == 200 and empty.json() == {"sign_in": None}
    saved = no_store(client.put(URL, json={"key": f" {KEY} "}))
    assert saved.status_code == 200
    sign_in = saved.json()["sign_in"]
    assert sign_in["status"] == "signed_in" and sign_in["key_hint"] == "…abcd" and sign_in["imported"] is False
    status = no_store(client.get(URL))
    assert status.json() == saved.json()
    for response in (saved, status):
        assert KEY not in response.text


@pytest.mark.parametrize("failure, code, detail", [
    (KeyRejected("x"), 422, "OpenCode rejected the API key."),
    (SubscriptionRequired("x"), 409, "No active OpenCode Go subscription."),
    (Unavailable("x"), 503, "OpenCode is temporarily unavailable. Try again later."),
])
def test_a_failed_put_maps_the_verdict_and_never_changes_the_saved_key(client, usage, failure, code, detail):
    client.put(URL, json={"key": KEY})
    before = client.get(URL).json()
    usage.outcome = failure
    response = no_store(client.put(URL, json={"key": OTHER}))
    assert response.status_code == code and response.json() == {"detail": detail}
    assert KEY not in response.text and OTHER not in response.text
    assert client.get(URL).json() == before and client.service.export() == KEY


@pytest.mark.parametrize("body", [{}, {"key": ""}, {"key": "   "}, {"key": "has space"}, {"key": "k" * 513}])
def test_malformed_keys_are_422_without_echoing_the_value_or_calling_opencode(client, usage, body):
    response = no_store(client.put(URL, json=body))
    assert response.status_code == 422 and "detail" in response.json()
    value = body.get("key", "").strip()
    assert not value or value not in response.text
    assert usage.calls == [] and client.service.export() is None


def test_check_is_404_without_a_sign_in(client):
    response = no_store(client.post(URL + "/check"))
    assert response.status_code == 404 and "detail" in response.json()


def test_check_updates_the_status_or_reports_a_transient_failure(client, usage):
    client.put(URL, json={"key": KEY})
    usage.outcome = KeyRejected("x")
    rejected = no_store(client.post(URL + "/check"))
    assert rejected.status_code == 200
    assert rejected.json()["sign_in"]["status"] == "sign_in_required"
    assert rejected.json()["sign_in"]["detail"] == "OpenCode rejected the API key."
    usage.outcome = SubscriptionRequired("x")
    assert client.post(URL + "/check").json()["sign_in"]["detail"] == "No active OpenCode Go subscription."
    usage.outcome = Unavailable("x")
    transient = no_store(client.post(URL + "/check"))
    assert transient.status_code == 503 and "detail" in transient.json()
    assert client.get(URL).json()["sign_in"]["status"] == "sign_in_required"  # unchanged by the outage
    usage.outcome = {"usage": {}}
    healthy = client.post(URL + "/check").json()["sign_in"]
    assert healthy["status"] == "signed_in" and healthy["detail"] is None
    assert KEY not in client.get(URL).text


def test_delete_reports_whether_a_key_was_forgotten(client):
    client.put(URL, json={"key": KEY})
    first = no_store(client.delete(URL))
    assert first.status_code == 200 and first.json() == {"removed": True}
    assert no_store(client.delete(URL)).json() == {"removed": False}
    assert client.get(URL).json() == {"sign_in": None} and client.service.export() is None


def test_an_unexpected_service_failure_is_a_generic_503_without_details(client, monkeypatch):
    def broken(self):
        raise RuntimeError(f"database says {KEY}")
    monkeypatch.setattr("sandbox.opencode._service.SignInService.view", broken)
    response = no_store(client.get(URL))
    assert response.status_code == 503 and KEY not in response.text
