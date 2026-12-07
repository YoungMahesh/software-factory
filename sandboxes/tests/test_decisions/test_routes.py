"""FastAPI route and maintenance-admission tests for `/api/decisions*`."""

from __future__ import annotations

import io
import tarfile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sandbox import web as sandbox_web
from sandbox.config_store import StoredFile
from sandbox.decisions import DecisionEvidence, DecisionLeakCheck, DecisionStore, _routes as decision_routes
from sandbox.deployments import _admission
from sandbox.deployments._state import DeploymentState, dispatch
from sandbox.projects._comparison import AreaFinding, ComparisonReport, Proposal
from sandbox.projects._comparison_store import ComparisonStore
from sandbox.projects._filing import FilingDeps
from sandbox.projects._leak_guard import GuardSources
from sandbox.projects._leak_secrets import SecretValues
from sandbox.projects._manifest import ProjectManifestStore


class MemoryConfig:
    """In-memory Central Config Store stub for decision route tests."""

    def __init__(self) -> None:
        self.files: dict[str, tuple[str, bytes]] = {}
        self.seq = 0

    def read(self, path: str) -> StoredFile | None:
        item = self.files.get(path)
        return StoredFile(path=path, sha=item[0], content=item[1]) if item else None

    def write(self, path: str, content: bytes, message: str, *, expected_sha: str | None = None) -> StoredFile:
        del message, expected_sha
        self.seq += 1
        sha = f"v{self.seq}"
        self.files[path] = (sha, content)
        return StoredFile(path=path, sha=sha, content=content)

    def list_directory(self, path: str) -> list[dict[str, str]]:
        prefix = path.rstrip("/") + "/"
        seen: set[str] = set()
        out: list[dict[str, str]] = []
        for full in sorted(self.files):
            if not full.startswith(prefix):
                continue
            rest = full[len(prefix):]
            name = rest.split("/", 1)[0]
            if name in seen:
                continue
            seen.add(name)
            out.append({"name": name, "type": "dir" if "/" in rest else "file"})
        return out


def _client(monkeypatch) -> tuple[TestClient, MemoryConfig, DecisionStore]:
    cfg = MemoryConfig()
    store = DecisionStore(cfg)
    monkeypatch.setenv("WEB_UI_USERNAME", "admin")
    monkeypatch.setenv("WEB_UI_PASSWORD", "test-pass")
    monkeypatch.setattr(decision_routes, "_stores", lambda: ("example-org", "gh-token", cfg, store))
    return TestClient(sandbox_web.app), cfg, store


def test_decisions_endpoints_require_basic_auth(monkeypatch) -> None:
    client, _, _ = _client(monkeypatch)
    assert client.get("/api/decisions").status_code == 401
    resp = client.get("/api/decisions", auth=("admin", "test-pass"))
    assert resp.status_code == 200
    assert resp.json() == []


def test_create_list_get_and_answer_feature_adoption_decision(monkeypatch) -> None:
    client, cfg, _ = _client(monkeypatch)
    ProjectManifestStore(cfg).register("example-service")

    created = client.post(
        "/api/decisions",
        auth=("admin", "test-pass"),
        json={
            "kind": "project-feature-adoption",
            "repo": "example-service",
            "features": ["auth"],
            "signup_emails": ["operator@example.com"],
            "evidence": [{"label": "Scan", "detail": "pg in src/db.ts"}],
        },
    )
    assert created.status_code == 201
    body = created.json()
    assert body["kind"] == "project-feature-adoption"
    assert body["repo"] == "example-service"
    assert body["state"] == "pending"
    assert body["sha256_valid"] is True
    assert set(body["details"]["features"]) == {"web", "database", "auth"}
    assert "Auth allowlist (operator@example.com)" in body["exact_text"]
    assert "gh-token" not in created.text

    listed = client.get("/api/decisions?state=pending&repo=example-service", auth=("admin", "test-pass"))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [body["id"]]

    single = client.get(f"/api/decisions/{body['id']}", auth=("admin", "test-pass"))
    assert single.status_code == 200
    assert single.json()["id"] == body["id"]

    mismatch = client.post(
        f"/api/decisions/{body['id']}/answer",
        auth=("admin", "test-pass"),
        json={"decision": "approved", "expected_sha256": "0" * 64},
    )
    assert mismatch.status_code == 409

    approved = client.post(
        f"/api/decisions/{body['id']}/answer",
        auth=("admin", "test-pass"),
        json={"decision": "approved", "expected_sha256": body["sha256"], "note": "Ship it"},
    )
    assert approved.status_code == 200
    ans = approved.json()
    assert ans["state"] == "approved"
    assert ans["answer"]["decision"] == "approved"
    assert ans["answer"]["features"] == body["details"]["features"]

    repeat = client.post(
        f"/api/decisions/{body['id']}/answer",
        auth=("admin", "test-pass"),
        json={"decision": "declined", "expected_sha256": body["sha256"]},
    )
    assert repeat.status_code == 409


def test_absorption_proposal_decision_runs_leak_guard(monkeypatch) -> None:
    client, cfg, _ = _client(monkeypatch)
    ProjectManifestStore(cfg).register("example-service")
    ComparisonStore(cfg).save(
        "example-service",
        ComparisonReport(
            compared_commit="a" * 40,
            areas=(AreaFinding(area="auth", verdict="project-better", reason="sessions ok"),),
            proposals=(
                Proposal(
                    id="auth-revoke-active-sessions-on-password-change",
                    area="auth",
                    title="Revoke active sessions on password change",
                    criterion="safer-default",
                    evidence="Old sessions stay active after a password reset in auth flow.",
                    generality="Applies to any session-backed app.",
                ),
            ),
        ),
    )
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo("repo/README.md")
        data = b"clean file\n"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    archive_bytes = buf.getvalue()

    monkeypatch.setattr(
        decision_routes,
        "build_deps",
        lambda owner, repo, token, repository, store: FilingDeps(
            sources=GuardSources(
                project=lambda: ("a" * 40, archive_bytes),
                factory=lambda: archive_bytes,
                secrets=lambda: SecretValues(),
            ),
            create_issue=lambda *a: "",
        ),
    )

    resp = client.post(
        "/api/decisions",
        auth=("admin", "test-pass"),
        json={
            "kind": "absorption-proposal",
            "repo": "example-service",
            "proposal_id": "auth-revoke-active-sessions-on-password-change",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["kind"] == "absorption-proposal"
    assert data["leak_check"]["passed"] is True
    assert "example-service" not in data["exact_text"]


def test_blocked_leak_check_cannot_be_approved_via_api(monkeypatch) -> None:
    client, _, store = _client(monkeypatch)
    blocked = store.create(
        kind="absorption-proposal",
        subject="example-service/bad",
        repo="example-service",
        title="Blocked proposal",
        exact_text="Contains leaked item",
        evidence=[DecisionEvidence(label="Guard", detail="failed")],
        leak_check=DecisionLeakCheck(passed=False, refusals=("Matched secret",)),
    )
    resp = client.post(
        f"/api/decisions/{blocked.id}/answer",
        auth=("admin", "test-pass"),
        json={"decision": "approved", "expected_sha256": blocked.sha256},
    )
    assert resp.status_code == 409


def test_maintenance_allows_read_only_decisions_and_project_detail_only(tmp_path, monkeypatch) -> None:
    state = DeploymentState(root_dir=tmp_path)
    state.close_admission("upgrade")
    monkeypatch.setenv("FACTORY_MAINTENANCE_TRACKING", "1")
    monkeypatch.setattr(_admission, "_send_override", lambda op, *args, **kwargs: dispatch(state, op, args, kwargs))

    app = FastAPI()
    app.add_middleware(_admission.MaintenanceMiddleware)

    @app.get("/api/decisions")
    def _list():
        return []

    @app.get("/api/decisions/{decision_id}")
    def _one(decision_id: str):
        return {"id": decision_id}

    @app.post("/api/decisions")
    def _create():
        return {"created": True}

    @app.get("/api/projects/{repo}/detail")
    def _detail(repo: str):
        return {"repo": repo}

    @app.post("/api/projects/connect")
    def _connect():
        return {"connected": True}

    tc = TestClient(app)
    assert tc.get("/api/decisions").status_code == 200
    assert tc.get("/api/decisions/dec-1").status_code == 200
    assert tc.get("/api/projects/example-service/detail").status_code == 200
    assert tc.post("/api/decisions").status_code == 503
    assert tc.post("/api/projects/connect").status_code == 503
