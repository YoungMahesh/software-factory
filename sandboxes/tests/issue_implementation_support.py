"""Shared fixtures for issue-page implementation dispatch tests."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx

from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.automations import AutomationStore, Readiness, Task
from sandbox.automations._github import AutomationGitHub
from sandbox.automations._models import ModelSelection
from sandbox.issue_workspace import (
    GitBaseline,
    IssueVersion,
    IssueWorkspaceService,
    IssueWorkspaceStore,
    VerificationAnswer,
    VerificationBaseline,
    VerificationEvidence,
    VerificationQuestion,
    VerificationResult,
    VerificationRound,
    VerificationSession,
)

ROOT = Path(__file__).resolve().parents[2]
CATALOG = RepositoryCatalogCache(
    org="acme",
    repos=[
        CachedGitHubRepo(
            full_name="acme/widgets",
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
    },
    {
        "provider": "claude",
        "model": "claude-subagent",
        "option_key": "effort",
        "options": ["low", "high"],
        "default_option": "high",
    },
]
ORCHESTRATOR = {
    "provider": "codex",
    "sign_in_id": "codex-ready",
    "model": "gpt-verification",
    "options": {"reasoningEffort": "high"},
}
SUBAGENT = {
    "provider": "claude",
    "sign_in_id": "claude-ready",
    "model": "claude-subagent",
    "options": {"effort": "high"},
}


def git(*args: str, cwd: Path | None = None) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(cwd or ROOT),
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


def commit(work: Path, path: str, text: str) -> str:
    (work / path).write_text(text, encoding="utf-8")
    git("add", path, cwd=work)
    git("commit", "-m", f"Change {path}", cwd=work)
    return git("rev-parse", "HEAD", cwd=work)


def remote_with_main(tmp_path: Path) -> tuple[Path, Path, str]:
    remote = tmp_path / "remote.git"
    git("init", "--bare", "--initial-branch=main", str(remote))
    work = tmp_path / "work"
    git("clone", str(remote), str(work))
    first = commit(work, "README.md", "first\n")
    git("push", "origin", "main", cwd=work)
    return remote, work, first


def move_main(work: Path, text: str = "second\n") -> str:
    latest = commit(work, "README.md", text)
    git("push", "origin", "main", cwd=work)
    return latest


def issue_row(
    number: int = 9,
    *,
    repo: str = "acme/widgets",
    title: str = "Verify this Issue",
    state: str = "open",
    body: str = "Full Markdown body",
    labels: list[str] | None = None,
    updated_at: str = "2026-12-07T00:00:00Z",
):
    return {
        "number": number,
        "title": title,
        "state": state,
        "body": body,
        "html_url": f"https://github.com/{repo}/issues/{number}",
        "updated_at": updated_at,
        "labels": [{"name": name} for name in (labels or ["bug"])],
    }


def dependency(number: int, *, state: str = "closed", repo: str = "acme/widgets"):
    return {
        "number": number,
        "title": f"Dependency {number}",
        "state": state,
        "html_url": f"https://github.com/{repo}/issues/{number}",
    }


def pull_row(number: int = 12, *, repo: str = "acme/widgets", issue: int = 9):
    marker = (
        "<!-- software-factory-automation:task=task;"
        f"issue={repo}#{issue};run={'a' * 32} -->"
    )
    return {
        "number": number,
        "state": "open",
        "html_url": f"https://github.com/{repo}/pull/{number}",
        "body": marker,
    }


def handler_for(
    *,
    repo: str = "acme/widgets",
    issue: int = 9,
    row: dict | None = None,
    blocked_by: list[dict] | None = None,
    pulls: list[dict] | None = None,
    dependency_status: int = 200,
):
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request):
        path, method = request.url.path, request.method
        calls.append((method, path))
        if path == f"/repos/{repo}/issues/{issue}":
            return httpx.Response(200, json=row or issue_row(issue, repo=repo))
        if path.endswith("/dependencies/blocked_by"):
            return httpx.Response(dependency_status, json=blocked_by or [])
        if path.endswith("/dependencies/blocking"):
            return httpx.Response(dependency_status, json=[])
        if path == f"/repos/{repo}/pulls":
            return httpx.Response(200, json=pulls or [])
        return httpx.Response(404, json={"message": "not found"})

    return handler, calls


def github_for(tmp_path: Path, handler):
    return AutomationGitHub(
        SimpleNamespace(get_repo_catalog=lambda: CATALOG),
        AutomationStore(tmp_path / "factory.db"),
        token_resolver=lambda: "synthetic-token",
        http_transport=httpx.MockTransport(handler),
    )


def settings_task(
    *,
    repo: str = "acme/widgets",
    ready: bool = True,
    digest: str | None = "sha256:" + "b" * 64,
    detail: str = "all tools present",
    required_checks: list[list[str]] | None = None,
) -> Task:
    return Task(
        id="task",
        name="Repository automation",
        repo=repo,
        branch="main",
        prompt="Repository automation prompt",
        required_checks=required_checks
        if required_checks is not None
        else [["pytest", "-q"]],
        readiness=Readiness(ready=ready, detail=detail),
        image_digest=digest,
        models=[
            ModelSelection(
                provider="codex",
                sign_in_id="codex-ready",
                model="gpt-verification",
            )
        ],
    )


def service_for(
    tmp_path: Path,
    handler,
    *,
    remote: Path | None = None,
    store: IssueWorkspaceStore | None = None,
    github=None,
):
    db = tmp_path / "factory.db"
    if store is None:
        automations = AutomationStore(db)
        store = IssueWorkspaceStore(db, automations=automations)
    return IssueWorkspaceService(
        CATALOG,
        "acme",
        github or github_for(tmp_path, handler),
        store=store,
        model_catalog=lambda: MODELS,
        sign_in_ready=lambda provider, sign_in: (
            sign_in in {"codex-ready", "claude-ready"}
        ),
        baseline_factory=lambda root: GitBaseline(
            root, remote_resolver=lambda _repo: remote.as_uri()
        ),
    )


def save_issue_version(store: IssueWorkspaceStore, detail) -> IssueVersion:
    return IssueVersion(
        title=detail.title,
        body=detail.body,
        labels=detail.labels,
        fingerprint=detail.fingerprint,
        updated_at=detail.updated_at,
    )


def findings() -> VerificationResult:
    return VerificationResult(
        recommendation="valid",
        summary="The endpoint still exists and the Issue remains valid.",
        evidence=[
            VerificationEvidence(
                file="src/app.py",
                lines="10-20",
                note="The endpoint is still registered.",
            )
        ],
    )


def answered_round() -> VerificationRound:
    question = VerificationQuestion(
        id="r1-1",
        round=1,
        text="Should the old endpoint be removed?",
        recommended_answer="Yes, remove it",
        state="answered",
        answer=VerificationAnswer(mode="custom", text="Keep it and add a test."),
    )
    return VerificationRound(
        index=1,
        state="submitted",
        questions=[question],
        findings=findings().model_copy(update={"questions": []}),
        submitted_at="2026-12-07T02:10:00Z",
    )


def ready_session(
    store: IssueWorkspaceStore,
    detail,
    commit_sha: str,
    *,
    state: str = "ready",
    rounds: list[VerificationRound] | None = None,
    findings_value: VerificationResult | None = None,
    model: dict | None = None,
) -> VerificationSession:
    from sandbox.automations._models import ModelSelection

    session = VerificationSession(
        id="s" * 32,
        repo=detail.repo,
        number=detail.number,
        state=state,
        issue_version=save_issue_version(store, detail),
        baseline=VerificationBaseline(
            commit=commit_sha, verified_at="2026-12-07T02:00:00Z"
        ),
        model=ModelSelection.model_validate(model or ORCHESTRATOR),
        findings=findings_value if findings_value is not None else findings(),
        rounds=rounds if rounds is not None else [answered_round()],
        verified_at="2026-12-07T03:00:00Z",
        finished_at="2026-12-07T03:00:00Z",
    )
    saved, _created = store.create_or_active(session)
    return saved
