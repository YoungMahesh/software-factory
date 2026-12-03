"""GET /api/providers: the structural manifest, Basic-authenticated like the other Factory Backend routes (ADR 0149)."""

import pytest
from fastapi.testclient import TestClient

from sandbox.web import create_app

URL = "/api/providers"
PREFIX_KEYS = {"codex": "CODEX_PROFILE_VOLUME_PREFIX", "claude": "CLAUDE_PROFILE_VOLUME_PREFIX"}
POOL = {"labels": ["A", "B", "C"], "sandbox_labels": ["A", "C"], "refresher_label": "B"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "private-password")
    monkeypatch.delenv("FACTORY_MAINTENANCE_TRACKING", raising=False)
    with TestClient(create_app()) as client:
        client.auth = ("operator", "private-password")
        yield client


def test_manifest_requires_basic_auth(client):
    client.auth = None
    response = client.get(URL)
    assert response.status_code == 401
    assert "Authorization" not in response.text


def test_manifest_lists_providers_in_dashboard_order_with_structural_facts_only(client):
    response = client.get(URL)
    assert response.status_code == 200
    assert response.json() == [
        {"id": "codex", "title": "Codex", "quota": True, "automation": True,
         "pool": {**POOL, "prefix_setting_key": PREFIX_KEYS["codex"]}},
        {"id": "claude", "title": "Claude", "quota": True, "automation": True,
         "pool": {**POOL, "prefix_setting_key": PREFIX_KEYS["claude"]}},
        {"id": "antigravity", "title": "Antigravity", "quota": True, "automation": True, "pool": None},
        {"id": "opencode", "title": "OpenCode", "quota": True, "automation": False, "pool": None},
    ]
