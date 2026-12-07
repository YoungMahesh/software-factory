"""Shared fixtures for reviewed Close/Update Issue actions.

The GitHub collaborator is a scripted ``httpx.MockTransport``; the main baseline is
a real temporary bare Git remote reached through ``GitBaseline``.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.automations import AutomationStore
from sandbox.automations._github import AutomationGitHub
from sandbox.issue_workspace import (
    GitBaseline,
    IssueWorkspaceService,
    VerificationBaseline,
    VerificationEvidence,
    VerificationResult,
    create_router,
)
from sandbox.issue_workspace._store import IssueWorkspaceStore

REPO = "acme/widgets"
NUMBER = 9
CATALOG = RepositoryCatalogCache(
    org="acme",
    repos=[
        CachedGitHubRepo(
            full_name=REPO,
            name="widgets",
            owner="acme",
            default_branch="main",
        )
    ],
)
MODELS = [
    {
        "provider": "codex",
        "model": "gpt-verification",
        "option_key": "reasoningEffort",
        "options": ["low", "high"],
        "default_option": "low",
    }
]
MODEL = {
    "provider": "codex",
    "sign_in_id": "sign-in-1",
    "model": "gpt-verification",
    "options": {"reasoningEffort": "high"},
}


def fingerprint(title: str, body: str, labels: list[str]) -> str:
    spec = json.dumps(
        {"title": title, "body": body, "labels": sorted(labels)},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(spec.encode()).hexdigest()


def issue_row(
    *, state: str = "open", title: str = "Verify this Issue", body: str = "Full body"
) -> dict:
    return {
        "number": NUMBER,
        "title": title,
        "state": state,
        "body": body,
        "html_url": f"https://github.com/{REPO}/issues/{NUMBER}",
        "updated_at": "2026-12-07T00:00:00Z",
        "labels": [{"name": "bug"}],
    }


class GitHubFixture:
    """Mutable Issue and comment state exposed through MockTransport."""

    def __init__(self, issue: dict | None = None):
        self.issue = issue or issue_row()
        self.comments: list[dict] = []
        self.calls: list[tuple[str, str, dict | None]] = []
        self.fail_comment = False
        self.fail_comment_after_post = False
        self.fail_comments_read = False
        self.fail_close = 0
        self.fail_update_after_apply = 0

    def handler(self, request: httpx.Request):
        body = None
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                body = None
        self.calls.append((request.method, request.url.path, body))
        path = request.url.path
        issue_path = f"/repos/{REPO}/issues/{NUMBER}"
        comments_path = f"{issue_path}/comments"
        if path in (
            f"/repos/{REPO}/issues/{NUMBER}/dependencies/blocked_by",
            f"/repos/{REPO}/issues/{NUMBER}/dependencies/blocking",
        ):
            return httpx.Response(200, json=[])
        if path == issue_path and request.method == "GET":
            return httpx.Response(200, json=dict(self.issue))
        if path == comments_path and request.method == "GET":
            if self.fail_comments_read:
                return httpx.Response(503, json={"message": "synthetic"})
            return httpx.Response(200, json=list(self.comments))
        if path == comments_path and request.method == "POST":
            if self.fail_comment:
                return httpx.Response(500, json={"message": "synthetic"})
            comment = {
                "id": len(self.comments) + 1,
                "body": body.get("body", "") if body else "",
                "html_url": f"https://github.com/{REPO}/issues/{NUMBER}#issuecomment-{len(self.comments) + 1}",
            }
            self.comments.append(comment)
            if self.fail_comment_after_post:
                self.fail_comment_after_post = False
                return httpx.Response(500, json={"message": "synthetic"})
            return httpx.Response(201, json=comment)
        if path == issue_path and request.method == "PATCH":
            payload = body or {}
            if payload.get("state") == "closed":
                if self.fail_close:
                    self.fail_close -= 1
                    return httpx.Response(500, json={"message": "synthetic"})
                self.issue["state"] = "closed"
            for key in ("title", "body"):
                if key in payload:
                    self.issue[key] = payload[key]
            if self.fail_update_after_apply:
                self.fail_update_after_apply -= 1
                return httpx.Response(500, json={"message": "synthetic"})
            return httpx.Response(200, json=dict(self.issue))
        return httpx.Response(404, json={"message": "not found"})

    def mutation_calls(self) -> list[tuple[str, str, dict | None]]:
        return [call for call in self.calls if call[0] in {"POST", "PATCH"}]

    def comment_bodies(self) -> list[str]:
        return [comment["body"] for comment in self.comments]


def service_for(
    tmp_path: Path,
    fixture: GitHubFixture,
    *,
    baseline: GitBaseline | None = None,
    store: IssueWorkspaceStore | None = None,
) -> tuple[IssueWorkspaceService, IssueWorkspaceStore]:
    automations = AutomationStore(tmp_path / "factory.db")
    store = store or IssueWorkspaceStore(
        tmp_path / "factory.db", automations=automations
    )
    github = AutomationGitHub(
        SimpleNamespace(),
        automations,
        token_resolver=lambda: "synthetic-token",
        http_transport=httpx.MockTransport(fixture.handler),
    )
    service = IssueWorkspaceService(
        CATALOG,
        "acme",
        github,
        store=store,
        baseline_factory=(lambda _root: baseline) if baseline is not None else None,
        model_catalog=lambda: MODELS,
        sign_in_ready=lambda provider, sign_in: sign_in == "sign-in-1",
    )
    return service, store


def client_for(
    service: IssueWorkspaceService, *, auth=lambda request: True
) -> TestClient:
    app = FastAPI()
    app.include_router(create_router(lambda: service, management_permission=auth))
    return TestClient(app)


def start(client: TestClient) -> dict:
    response = client.post(
        "/api/issue-workspace/sessions",
        json={"repo": "widgets", "number": NUMBER, "model": MODEL},
    )
    assert response.status_code == 200, response.text
    return response.json()


def findings(
    *,
    close_comment: str | None = "The feature is already implemented on main.",
    proposed_title: str | None = None,
    proposed_body: str | None = None,
) -> VerificationResult:
    return VerificationResult(
        recommendation="update" if proposed_title or proposed_body else "close",
        summary="Reviewed findings.",
        evidence=[VerificationEvidence(file="src/app.py", lines="1-5")],
        proposed_title=proposed_title,
        proposed_body=proposed_body,
        close_comment=close_comment,
    )


def ready_session(
    client: TestClient,
    store: IssueWorkspaceStore,
    fixture: GitHubFixture,
    *,
    baseline: GitBaseline | None = None,
    result: VerificationResult | None = None,
) -> dict:
    session = start(client)
    if baseline is not None:
        baseline_commit = baseline.resolve(REPO)
        baseline_record = VerificationBaseline(
            ref="refs/heads/main",
            commit=baseline_commit,
            verified_at="2026-12-07T02:00:00Z",
        )
    else:
        baseline_record = None
    store.update_session(
        session["id"],
        state="ready",
        findings=result or findings(),
        baseline=baseline_record,
        verified_at="2026-12-07T02:00:00Z",
        finished_at="2026-12-07T02:00:00Z",
    )
    fixture.calls.clear()
    return client.get(f"/api/issue-workspace/sessions/{session['id']}").json()


def action(
    client: TestClient,
    session: dict,
    payload: dict,
):
    return client.post(
        f"/api/issue-workspace/sessions/{session['id']}/actions",
        json={"expected_version": session["issue_version"]["fingerprint"], **payload},
    )


def git(*args: str, cwd: Path | None = None) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(cwd or Path.cwd()),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def remote_with_main(tmp_path: Path) -> tuple[Path, Path, str]:
    remote = tmp_path / "remote.git"
    git("init", "--bare", "--initial-branch=main", str(remote))
    work = tmp_path / "work"
    git("clone", str(remote), str(work))
    (work / "README.md").write_text("first\n", encoding="utf-8")
    git("add", "README.md", cwd=work)
    git("commit", "-m", "first", cwd=work)
    git("push", "origin", "main", cwd=work)
    first = git("rev-parse", "HEAD", cwd=work)
    return remote, work, first


def advance_main(work: Path) -> str:
    (work / "README.md").write_text("second\n", encoding="utf-8")
    git("add", "README.md", cwd=work)
    git("commit", "-m", "second", cwd=work)
    git("push", "origin", "main", cwd=work)
    return git("rev-parse", "HEAD", cwd=work)


def baseline_for(tmp_path: Path, remote: Path) -> GitBaseline:
    return GitBaseline(
        tmp_path / "repository-cache",
        remote_resolver=lambda _repo: remote.as_uri(),
    )
