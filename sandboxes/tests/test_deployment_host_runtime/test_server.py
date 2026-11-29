"""Tests for the private host Deployment Backend HTTP boundary."""

from fastapi.testclient import TestClient

from sandbox.deployment_host import _server


class Store:
    def __init__(self):
        self.queued = []

    def control_status(self):
        return {"enabled": True, "submissions": True, "active_config": "factory-config-" + "a" * 40}

    def list_jobs(self, _kind=None):
        return []

    def enqueue(self, kind, commit=None):
        value = {
            "kind": kind,
            "commit": commit,
            "deploy_id": "job-1",
            "config_id": "factory-config-private-reference",
            "claimed_by": "private-worker-id",
        }
        self.queued.append(value)
        return value


def test_authenticated_enqueue_uses_active_snapshot(monkeypatch):
    store = Store()
    monkeypatch.setattr(_server, "_store", lambda: store)
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "secret")
    response = TestClient(_server.app).post(
        "/api/docs/deploy", auth=("operator", "secret"), json={"commit": "1" * 40}
    )
    assert response.status_code == 202
    assert store.queued[0]["config_id"] == "factory-config-private-reference"
    assert "config_id" not in response.json()
    assert "claimed_by" not in response.json()


def test_enqueue_rejects_unpinned_short_commit(monkeypatch):
    monkeypatch.setattr(_server, "_store", Store)
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "secret")
    response = TestClient(_server.app).post(
        "/api/resources/deploy", auth=("operator", "secret"), json={"commit": "abc"}
    )
    assert response.status_code == 422


def test_authentication_is_required(monkeypatch):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "secret")
    response = TestClient(_server.app).get("/api/docs/deploy")
    assert response.status_code == 401
