"""The quota-cron sidecar only wakes the Factory Backend every five minutes; the backend decides what is due."""

import base64
import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import MagicMock
import urllib.error

import pytest

SIDECAR = Path(__file__).resolve().parents[3] / "dashboard" / "quota-cron" / "run.py"


@pytest.fixture(scope="module")
def cron():
    spec = importlib.util.spec_from_file_location("quota_cron_run", SIDECAR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeBackend:
    """Scripts the next HTTP outcome and records the requests the sidecar sent."""

    def __init__(self):
        self.requests, self.status, self.body, self.error = [], 202, b"{}", None

    def respond(self, status, body=b"{}"):
        self.status, self.body, self.error = status, body, None

    def fail(self, error):
        self.error = error

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        response = MagicMock(status=self.status)
        response.read.return_value = self.body
        response.__enter__.return_value = response
        return response


@pytest.fixture
def backend(cron, monkeypatch):
    monkeypatch.setenv("SANDBOX_CONTROL_PLANE_URL", "http://factory-backend:8000/")
    monkeypatch.setenv("WEB_UI_USERNAME", "admin")
    monkeypatch.setenv("WEB_UI_PASSWORD", "secret")
    fake = FakeBackend()
    monkeypatch.setattr(cron.urllib.request, "build_opener", lambda *handlers: fake)
    return fake


@pytest.mark.parametrize("now", [0.0, 0.4, 1.0, 120.5, 299.0, 299.999, 1_796_083_201.3, 1_796_083_499.9])
def test_ticks_land_on_wall_clock_multiples_of_five_minutes(cron, now):
    wake = now + cron.seconds_until_next_tick(now)
    assert wake % 300 == pytest.approx(0, abs=1) or wake % 300 == pytest.approx(300, abs=1)
    assert 1 <= cron.seconds_until_next_tick(now) <= 300


def test_a_wake_exactly_on_a_boundary_waits_for_the_next_one(cron):
    assert cron.seconds_until_next_tick(600.0) == 300
    assert cron.seconds_until_next_tick(599.5) == 1  # Never a zero-length sleep.


@pytest.mark.parametrize("body,expected", [
    (b'{"skipped":"not_due","next_due_at":"2026-11-27T15:30:00Z"}', True),
    (b'{"skipped":"something_else"}', False),
    (b'{"id":"run","source":"cron"}', False),
    (b"[]", False), (b"null", False), (b"", False), (b"not json", False),
])
def test_only_the_not_due_body_is_recognised(cron, body, expected):
    assert cron.is_not_due(body) is expected


def test_a_dispatched_run_is_posted_with_basic_auth_and_logged(cron, backend, capsys):
    backend.respond(202, b'{"id":"abc","source":"cron"}')
    cron.refresh()
    request, timeout = backend.requests[0]
    assert (request.get_method(), request.full_url, request.data) == ("POST", "http://factory-backend:8000/api/quotas/refresh", b'{"source":"cron"}')
    assert request.get_header("Authorization") == "Basic " + base64.b64encode(b"admin:secret").decode()
    assert timeout == 60
    assert capsys.readouterr().out == "Quota refresher dispatched: HTTP 202\n"


def test_a_not_due_tick_is_silent(cron, backend, capsys):
    backend.respond(200, json.dumps({"skipped": "not_due", "next_due_at": "2026-11-27T15:30:00Z"}).encode())
    cron.refresh()
    assert capsys.readouterr().out == ""


def test_an_unexpected_ok_body_is_still_reported(cron, backend, capsys):
    backend.respond(200, b'{"hello":"world"}')
    cron.refresh()
    assert capsys.readouterr().out == "Quota refresher dispatched: HTTP 200\n"


def test_rejections_and_connection_failures_are_logged_without_crashing(cron, backend, capsys):
    backend.fail(urllib.error.HTTPError("http://factory-backend:8000", 409, "Conflict", {}, io.BytesIO(b"")))
    cron.refresh()
    backend.fail(urllib.error.URLError("refused"))
    cron.refresh()
    backend.fail(TimeoutError())
    cron.refresh()
    assert capsys.readouterr().out.splitlines() == [
        "Quota refresher dispatch rejected: HTTP 409",
        "Quota refresher dispatch failed: connection error or timeout",
        "Quota refresher dispatch failed: connection error or timeout",
    ]


def test_an_untrusted_control_plane_origin_is_refused_before_any_request(cron, backend, monkeypatch):
    monkeypatch.setenv("SANDBOX_CONTROL_PLANE_URL", "http://evil.example")
    with pytest.raises(ValueError, match="HTTPS or factory-backend"):
        cron.refresh()
    assert backend.requests == []
