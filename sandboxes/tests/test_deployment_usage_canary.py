"""The dashboard deployment must prove the public writer route reaches the Factory Backend."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sandbox.deployments import _usage_canary
from sandbox.deployments._usage_canary import UsageIngressError, verify_public_usage

ORIGIN = "https://apps.example.com"
AUTH = ("operator", "secret")


def _response(status: int, *, body=None, text: str = "") -> SimpleNamespace:
    def json():
        if body is None:
            raise ValueError("no JSON body")
        return body

    return SimpleNamespace(status_code=status, json=json, text=text)


def _creds(token: str = "signed-token") -> SimpleNamespace:
    return _response(
        200, body={"T3_USAGE_TOKEN": token, "T3_USAGE_URL": f"{ORIGIN}/api/t3-usage"}
    )


def test_public_usage_canary_mints_reads_and_probes_upload(monkeypatch):
    calls: list[tuple[str, str, dict]] = []
    manifest_body = {"layout": "records-1", "files": []}

    def post(url, **kwargs):
        calls.append(("POST", url, kwargs))
        return _creds()

    def get(url, **kwargs):
        calls.append(("GET", url, kwargs))
        return _response(200, body=manifest_body)

    def put(url, **kwargs):
        calls.append(("PUT", url, kwargs))
        return _response(400, text="Invalid JSON")

    monkeypatch.setattr(_usage_canary.httpx, "post", post)
    monkeypatch.setattr(_usage_canary.httpx, "get", get)
    monkeypatch.setattr(_usage_canary.httpx, "put", put)

    verify_public_usage(ORIGIN, AUTH)

    assert [method for method, _, _ in calls] == ["POST", "GET", "PUT"]
    assert calls[0][1] == f"{ORIGIN}/api/t3-usage/tokens"
    assert calls[0][2]["auth"] == AUTH
    assert calls[1][2]["headers"]["Authorization"] == "Bearer signed-token"
    assert calls[2][1].startswith(
        f"{ORIGIN}/api/t3-usage/files/cache/deltas/deployment-canary-"
    )
    assert calls[2][2]["content"] == b"{"


def test_public_usage_canary_reports_the_dashboard_login_gate(monkeypatch):
    monkeypatch.setattr(_usage_canary.httpx, "post", lambda *a, **k: _creds())
    monkeypatch.setattr(
        _usage_canary.httpx,
        "get",
        lambda *a, **k: _response(401, text="Authentication required."),
    )

    with pytest.raises(
        UsageIngressError, match="manifest did not reach the Factory Backend"
    ):
        verify_public_usage(ORIGIN, AUTH)


def test_public_usage_canary_rejects_a_token_minting_failure(monkeypatch):
    monkeypatch.setattr(
        _usage_canary.httpx,
        "post",
        lambda *a, **k: _response(401, text="Authentication required."),
    )

    with pytest.raises(UsageIngressError, match="token request failed"):
        verify_public_usage(ORIGIN, AUTH)


def test_public_usage_canary_requires_the_backend_upload_contract(monkeypatch):
    monkeypatch.setattr(_usage_canary.httpx, "post", lambda *a, **k: _creds())
    monkeypatch.setattr(
        _usage_canary.httpx,
        "get",
        lambda *a, **k: _response(200, body={"layout": "records-1", "files": []}),
    )
    monkeypatch.setattr(
        _usage_canary.httpx,
        "put",
        lambda *a, **k: _response(401, text="Authentication required."),
    )

    with pytest.raises(UsageIngressError, match="upload contract failed"):
        verify_public_usage(ORIGIN, AUTH)
