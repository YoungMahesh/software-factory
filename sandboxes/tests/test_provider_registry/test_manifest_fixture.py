"""The dashboard's copy of GET /api/providers agrees with the backend (ADR 0149, decision 4).

The dashboard fixture is what its vitest suite checks `PROVIDER_UI` against. This test fails when the
Provider Registry or the manifest route changes without the fixture being updated.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sandbox.web import create_app

FIXTURE = Path(__file__).resolve().parents[3] / "dashboard/apps/web/tests/fixtures/provider-manifest.json"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "private-password")
    monkeypatch.delenv("FACTORY_MAINTENANCE_TRACKING", raising=False)
    with TestClient(create_app()) as client:
        client.auth = ("operator", "private-password")
        yield client


def test_dashboard_manifest_fixture_equals_the_backend_route(client):
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    response = client.get("/api/providers")
    assert response.status_code == 200
    assert response.json() == expected
