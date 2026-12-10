import json
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sandbox.apps._store import FactoryStateStore
from sandbox.testing import TestRunStore, create_router
from sandbox.testing._artifacts import ArtifactStore

AUTH = ("operator", "secret")
KEY = "synthetic-opencode-key-0001"


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_UI_USERNAME", "operator")
    monkeypatch.setenv("WEB_UI_PASSWORD", "secret")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", KEY)  # imported once as the saved OpenCode sign-in
    monkeypatch.delenv("FACTORY_BACKEND_LOCAL", raising=False)
    factory = FactoryStateStore(db_path=tmp_path / "factory.db")
    checks = {key: (lambda: True) for key in ("opencode_sign_in", "github_access", "fixture_repository", "testing_worker", "runner_image")}
    app = FastAPI()
    app.include_router(create_router(store=TestRunStore(factory.database), prerequisite_checks=checks, artifact_store=ArtifactStore(tmp_path), factory_store=factory))
    return TestClient(app), factory


def _body(request_id, selection=None):
    body = {"component": "automations", "suite": "live-issues", "client_request_id": request_id}
    if selection is not None:
        body["selection"] = selection
    return body


def test_omitted_selection_is_stored_as_the_deepseek_max_default(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch)
    created = client.post("/api/testing/runs", auth=AUTH, json=_body("request_sel_01"))
    assert created.status_code == 201
    assert created.json()["selection"] == {"provider": "opencode", "model": "opencode-go/deepseek-v4.1-flash", "thought_level": "max"}


def test_a_model_outside_the_ready_opencode_catalog_is_refused(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch)
    refused = client.post("/api/testing/runs", auth=AUTH, json=_body("request_sel_02", {"provider": "opencode", "model": "opencode-go/not-a-model", "thought_level": "max"}))
    assert refused.status_code == 422
    unknown_level = client.post("/api/testing/runs", auth=AUTH, json=_body("request_sel_03", {"provider": "opencode", "model": "opencode-go/deepseek-v4.1-flash", "thought_level": "ultra-nope"}))
    assert unknown_level.status_code == 422


def test_the_saved_key_reaches_only_the_claiming_worker_and_is_never_stored(tmp_path, monkeypatch):
    client, _ = _client(tmp_path, monkeypatch)
    created = client.post("/api/testing/runs", auth=AUTH, json=_body("request_sel_04", {"provider": "opencode", "model": "opencode-go/deepseek-v4.1-flash", "thought_level": "high"}))
    run_id = created.json()["id"]
    claim = client.post("/api/testing/worker/claim", auth=AUTH, json={"worker_id": "worker", "lease_seconds": 60, "runner_image": "runner:v1"}).json()
    assert claim["id"] == run_id
    assert claim["runtime_secrets"] == {"OPENCODE_GO_API_KEY": KEY}
    read = client.get(f"/api/testing/runs/{run_id}", auth=AUTH).json()
    assert "runtime_secrets" not in read and KEY not in json.dumps(read)
    assert KEY not in json.dumps(client.get("/api/testing/runs?limit=5", auth=AUTH).json())
    raw = sqlite3.connect(tmp_path / "factory.db")
    try:
        stored = [str(value) for row in raw.execute("SELECT * FROM test_runs") for value in row]
    finally:
        raw.close()
    assert not any(KEY in value for value in stored)
