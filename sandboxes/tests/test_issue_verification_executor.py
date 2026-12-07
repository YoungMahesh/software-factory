"""Verification executor: preparation, selected-model execution, and analysis-only outcomes."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from types import SimpleNamespace

from sandbox.automations import AutomationStore, ModelSelection
from sandbox.issue_workspace import (
    IssueVersion,
    PreparationError,
    VerificationBaseline,
    VerificationSession,
)
from sandbox.issue_workspace._executor import VerificationExecutor
from sandbox.issue_workspace._store import IssueWorkspaceStore

NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)
IMAGE = "sha256:" + "a" * 64
RESULT = {
    "recommendation": "valid",
    "summary": "The Issue still applies to the current code",
    "evidence": [{"file": "src/app.py", "lines": "10-20", "code": "def app(): ..."}],
}


def make_session(state="queued"):
    session = VerificationSession(
        id="a" * 32,
        repo="acme/widgets",
        number=9,
        state=state,
        issue_version=IssueVersion(
            title="Verify this Issue",
            body="Full body",
            labels=["bug"],
            fingerprint="fingerprint",
            updated_at="2026-12-07T00:00:00Z",
        ),
        model=ModelSelection(
            provider="codex", sign_in_id="sign-in", model="verification"
        ),
    )
    return session


class FakeDocker:
    def __init__(self, root, session_id):
        self.directory = root / "automations" / "runs" / session_id
        self.state = self.directory / "state"
        self.workspace = self.directory / "workspace"
        self.output = self.directory / "output"
        self.name = "fixture"
        self.message_id = None
        self.stage_calls = []
        self.started = False
        self.removed = False
        self.projection_status = "completed"
        self.failure_class = None
        self.assistant = json.dumps(RESULT)

    def prepare(self):
        for directory in (self.state, self.workspace, self.output):
            directory.mkdir(parents=True, exist_ok=True)

    def stage(self, image, argv, **_kwargs):
        self.stage_calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def make_accessible(self):
        pass

    def start(self, image):
        self.started = True
        return self.name

    def tool(self, name, **_kwargs):
        if name == "t3_project_list":
            return {"projects": [{"id": "project", "workspaceRoot": "/workspace"}]}
        return {}

    def control(self, *, rpc, payload):
        if payload["type"] == "message.dispatch":
            self.message_id = payload["messageId"]
            self.prompt = payload["text"]
        return {}

    def projection(self, _thread):
        run = {
            "id": "t3-run",
            "userMessageId": self.message_id,
            "status": self.projection_status,
        }
        items = []
        if self.projection_status == "completed":
            items = [
                {"runId": "t3-run", "type": "assistant_message", "text": self.assistant}
            ]
        elif self.failure_class:
            items = [
                {
                    "runId": "t3-run",
                    "type": "error",
                    "ordinal": 1,
                    "failure": {"class": self.failure_class, "code": None},
                }
            ]
        return {
            "thread": {"runtimeMode": "full-access"},
            "runs": [run],
            "turnItems": items,
            "runtimeRequests": [],
        }

    def stop(self):
        pass

    def remove(self):
        self.removed = True


class FakeBaseline:
    def __init__(self, error=None):
        self.error = error
        self.saved = []

    def prepare(self, repo, destination):
        if self.error:
            raise self.error
        (destination / "src").mkdir(parents=True, exist_ok=True)
        (destination / "src" / "app.py").write_text("def app(): pass\n")
        return VerificationBaseline(commit="b" * 40, verified_at="2026-12-07T01:00:00Z")


class FakeCredentials:
    unavailable = []
    exhausted_quotas = set()

    def __init__(self, *args, **kwargs):
        self.saved = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def selection(self, entry):
        return {"instanceId": "fixture", "model": entry.model, "options": {}}

    def quota_key(self, entry):
        return entry.provider, entry.sign_in_id

    def save(self):
        self.saved = True


class FakeChecker:
    def __init__(self, ready=True):
        self.ready = ready
        self.task = None

    def check(self, task):
        self.task = task
        return {
            "readiness": self._readiness(),
            "image_digest": IMAGE if self.ready else None,
        }

    def preflight(self, task, image):
        self.task = task
        return {"readiness": self._readiness(), "image_digest": image}

    def _readiness(self):
        return {
            "ready": self.ready,
            "detail": "all tools present"
            if self.ready
            else "repo-bootstrap is missing",
            "checks": []
            if self.ready
            else [{"name": "repo-bootstrap", "ok": False}],
        }


class Harness:
    def __init__(self, tmp_path, *, baseline=None, credentials=None, checker=None):
        self.factory = SimpleNamespace(
            root_dir=tmp_path, db_path=tmp_path / "factory.db"
        )
        self.automations = AutomationStore(self.factory.db_path)
        self.store = IssueWorkspaceStore(
            self.factory.db_path,
            automations=self.automations,
            clock=lambda: NOW.timestamp(),
        )
        self.baseline = baseline or FakeBaseline()
        self.credentials = credentials or FakeCredentials
        self.checker = checker or FakeChecker()
        self.docker = None

        def docker_factory(root, session_id):
            if self.docker is None:
                self.docker = FakeDocker(root, session_id)
            return self.docker

        self.executor = VerificationExecutor(
            self.factory,
            self.store,
            docker_factory=docker_factory,
            credentials_factory=self.credentials,
            checker_factory=lambda _root: self.checker,
            baseline_factory=lambda _root: self.baseline,
            clock=lambda: NOW.timestamp(),
            sleep=lambda _seconds: None,
        )
        session, _created = self.store.create_or_active(make_session())
        claimed, self.fence = self.store.claim_queued("worker", NOW)
        self.session = claimed
        self.docker = FakeDocker(tmp_path, self.session.id)

    def run(self):
        return self.executor.execute(self.session, fence=self.fence)


def test_successful_verification_records_findings_baseline_and_image(tmp_path):
    harness = Harness(tmp_path)

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "ready"
    assert session.state == "ready"
    assert session.findings.recommendation == "valid"
    assert session.findings.evidence[0].file == "src/app.py"
    assert session.baseline.commit == "b" * 40
    assert session.image_digest == IMAGE
    assert session.verified_at
    assert harness.checker.task.repo == "acme/widgets"
    assert {row.name for row in harness.checker.task.required_tools} == {
        "pnpm",
        "npm",
        "uv",
        "repo-bootstrap",
    }
    assert harness.docker.stage_calls == [
        ["repo-bootstrap", "--directory", "/workspace", "--include", "python"]
    ]
    assert harness.docker.started is True
    assert harness.docker.removed is True


def test_verification_never_publishes_or_edits_github(tmp_path):
    harness = Harness(tmp_path)

    harness.run()

    commands = [argv[0] for argv in harness.docker.stage_calls]
    assert commands == ["repo-bootstrap"]
    assert not any(
        word in " ".join(argv).lower()
        for argv in harness.docker.stage_calls
        for word in ("push", "bundle", "pull-request", "publish")
    )
    assert not hasattr(harness.executor, "github_factory")


def test_agent_questions_pause_for_answers_and_release_state(tmp_path):
    result = {
        **RESULT,
        "questions": [
            {"text": "Should the old endpoint be removed?", "recommended_answer": "Yes"}
        ],
    }
    harness = Harness(tmp_path)
    harness.docker.assistant = json.dumps(result)

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "awaiting_answers"
    assert session.state == "awaiting_answers"
    assert session.finished_at is None
    assert session.questions[0].recommended_answer == "Yes"


def test_missing_main_is_a_preparation_error_with_no_assessment(tmp_path):
    harness = Harness(
        tmp_path,
        baseline=FakeBaseline(PreparationError("no remote main branch")),
    )

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "failed"
    assert session.failure_stage == "preparation"
    assert "Latest main preparation failed" in session.error
    assert session.findings is None
    assert harness.docker.started is False


def test_unavailable_runtime_image_is_a_preparation_error(tmp_path):
    harness = Harness(tmp_path, checker=FakeChecker(ready=False))

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "failed"
    assert session.failure_stage == "preparation"
    assert "repo-bootstrap" in session.error
    assert harness.docker.started is False


def test_preflight_tool_failure_is_a_preparation_error(tmp_path):
    class PreflightFails(FakeChecker):
        def preflight(self, task, image):
            return {
                "readiness": {
                    "ready": False,
                    "detail": "repo-bootstrap is missing",
                    "checks": [{"name": "repo-bootstrap", "ok": False}],
                },
                "image_digest": image,
            }

    harness = Harness(tmp_path, checker=PreflightFails())

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "failed"
    assert session.failure_stage == "preparation"
    assert "repo-bootstrap" in session.error
    assert harness.docker.started is False


def test_unavailable_selected_model_pauses_without_substitution(tmp_path):
    class Unavailable(FakeCredentials):
        unavailable = [{"provider": "codex", "sign_in_id": "sign-in", "reason": "gone"}]

    harness = Harness(tmp_path, credentials=Unavailable)

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "needs_decision"
    assert "choose another Sign-in" in session.error
    assert harness.docker.started is False


def test_quota_blocked_selected_model_pauses_without_substitution(tmp_path):
    class Blocked(FakeCredentials):
        exhausted_quotas = {("codex", "sign-in")}

    harness = Harness(tmp_path, credentials=Blocked)

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "quota_blocked"
    assert "quota" in session.error.lower()
    assert harness.docker.started is False


def test_quota_exhausted_attempt_pauses_instead_of_falling_back(tmp_path):
    harness = Harness(tmp_path)
    harness.docker.projection_status = "failed"
    harness.docker.failure_class = "usage_limit"
    harness.docker.assistant = "{}"

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "quota_blocked"
    assert "no model was substituted" in session.error
    assert harness.docker.started is True


def test_invalid_model_response_fails_the_execution_stage(tmp_path):
    harness = Harness(tmp_path)
    harness.docker.assistant = json.dumps(
        {"recommendation": "valid", "summary": "no evidence", "evidence": []}
    )

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "failed"
    assert session.failure_stage == "execution"
    assert "code reference" in session.error
    assert session.findings is None


def _git(*args, cwd=None):
    import os
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(cwd or "/tmp"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True
    ).stdout.strip()


def test_real_main_checkout_is_the_commit_recorded_on_the_session(tmp_path):
    from sandbox.issue_workspace import GitBaseline

    remote = tmp_path / "remote.git"
    _git("init", "--bare", "--initial-branch=main", str(remote))
    work = tmp_path / "work"
    _git("clone", str(remote), str(work))
    (work / "README.md").write_text("first\n")
    _git("add", "README.md", cwd=work)
    _git("commit", "-m", "first", cwd=work)
    head = _git("rev-parse", "HEAD", cwd=work)
    _git("push", "origin", "main", cwd=work)

    harness = Harness(
        tmp_path,
        baseline=GitBaseline(
            tmp_path / "cache", remote_resolver=lambda _repo: remote.as_uri()
        ),
    )

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "ready"
    assert session.baseline.commit == head
    assert head in harness.docker.prompt
    workspace_head = _git("rev-parse", "HEAD", cwd=harness.docker.workspace)
    assert workspace_head == head
