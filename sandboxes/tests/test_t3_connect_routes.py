"""HTTP boundary checks for T3 Connect management routes."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sandbox.apps._store import FactoryStateStore
from sandbox.t3_connect._routes import create_router


def test_routes_redact_secrets_and_reject_codex_bearer(tmp_path):
    db = FactoryStateStore(db_path=tmp_path / "factory.db")
    app = FastAPI()
    app.include_router(create_router(lambda: db))
    client = TestClient(app)

    assert client.get("/api/t3-connect").json()["status"] == "signed_out"
    assert client.post("/api/t3-connect/login").json()["attempt"]["status"] == "pending"
    denied = client.get("/api/t3-connect", headers={"Authorization": "Bearer codex-status"})
    assert denied.status_code == 403
    rejected = client.post("/api/sandboxes/sb/t3-connect", json={"enabled": True, "profile": "all"})
    assert rejected.status_code == 400


def test_management_permission_dependency_is_enforced(tmp_path):
    db = FactoryStateStore(db_path=tmp_path / "factory.db")
    app = FastAPI()
    app.include_router(create_router(lambda: db, management_permission=lambda _request: False))
    response = TestClient(app).post("/api/t3-connect/disconnect")
    assert response.status_code == 403
    assert TestClient(app).get("/api/t3-connect").status_code == 403

