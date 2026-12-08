"""Focused orchestration tests for the durable automation executor."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from sandbox.automation_runtime import RuntimeExecutor
from sandbox.automation_runtime._credentials import RuntimeCredentials
from sandbox.automation_runtime._execute import _Stopped
from sandbox.automations._models import ModelSelection, Readiness, Run, Task


BASE = "a" * 40


class Store:
    def __init__(self, status="running"):
        self.row = SimpleNamespace(status=status)
        self.writes = []

    def get_run(self, _):
        return self.row

    def update_run(self, run_id, *, fence=None, **values):
        assert fence == 7
        self.writes.append(values)
        for key, value in values.items():
            setattr(self.row, key, value)
        return self.row


class Container:
    def __init__(self, projections, shells=None):
        self.projections = list(projections)
        self.shells = list(shells or [])
        self.state = Path("/tmp/automation-test-state")
        self.workspace = Path("/tmp/automation-test-workspace")
        self.name = "factory-automation-test"
        self.calls = []
        self.meta = {}
        self.stopped = False

    def prepare(self):
        pass

    def inspect(self):
        return None

    def projection(self, _):
        return self.projections.pop(0)

    def threads(self):
        return self.shells.pop(0) if self.shells else {"threads": []}

    def tool(self, tool, **kwargs):
        self.calls.append((tool, kwargs))
        if tool == "t3_thread_launch":
            return {"threadId": "thread-1", "runId": "t3-1"}
        if tool == "t3_thread_send":
            return {"runId": "t3-2"}
        return {}

    def stop(self):
        self.stopped = True

    def stage(self, image, argv, **kwargs):
        self.calls.append(("stage", argv))
        if argv == ["fail-check"]:
            return SimpleNamespace(returncode=1)
        return SimpleNamespace(returncode=0)

    def make_accessible(self):
        self.calls.append(("make_accessible", []))


class Credentials:
    unavailable = []

    def selection(self, model):
        return {"instanceId": model.sign_in_id, "model": model.model,
                "options": dict(getattr(model, "options", {}))}

    def save(self):
        pass


class GitHub:
    def __init__(self, publication=None):
        self.publication, self.calls = publication or {"state": "published", "pr_url": "https://github.com/o/r/pull/1"}, 0

    def prepare_publication(self, *args, **kwargs):
        self.calls += 1
        return self.publication


def model(provider="codex"):
    return ModelSelection(provider=provider, sign_in_id=provider, model="test-model")


def task(*, models=None):
    return Task(id="task", name="Task", repo="o/r", prompt="Fix the issue", image_digest="sha256:" + "b" * 64,
                readiness={"ready": True}, models=models or [model()])


def run():
    return Run(id="1" * 32, task_id="task", task_revision=1, source="manual",
               status="running", deadline_at=(datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat())


def projection(status, *, failure=None, request=False, text=None, run_id="t3-1"):
    item = {"runId": run_id, "type": "assistant_message", "text": text or ""}
    items = [item]
    if failure:
        items.append({"runId": run_id, "type": "error", "ordinal": 1, "failure": {"class": failure}})
    return {"runs": [{"id": run_id, "status": status}], "turnItems": items,
            "runtimeRequests": ([{"runId": run_id, "status": "pending"}] if request else [])}


def executor(store=None, *, now=None):
    value = RuntimeExecutor.__new__(RuntimeExecutor)
    value.store = store or Store()
    value.clock = now or (lambda: datetime.now(timezone.utc).timestamp())
    value.sleep = lambda _: None
    value.poll_seconds = 0
    return value


def test_public_executor_check_and_unready_execute_contract(tmp_path):
    class Checker:
        def __init__(self, root):
            assert root == tmp_path

        def check(self, task_value):
            return {"readiness": {"ready": True, "detail": task_value.id, "checks": []},
                    "image_digest": "sha256:" + "c" * 64}

    class Driver:
        def __init__(self, *_args):
            self.state = tmp_path / "state"

        def prepare(self):
            pass

    class GithubDriver:
        def __init__(self, *_args):
            pass

    store = Store()
    public = RuntimeExecutor(SimpleNamespace(root_dir=tmp_path), store, docker_factory=Driver,
                             github_factory=GithubDriver, checker_factory=Checker)
    checked = public.check(task())
    assert checked["image_digest"].endswith("c" * 64)
    output = public.execute(task().model_copy(update={"readiness": Readiness(ready=False)}), run(), fence=7)
    assert output["status"] == "failed"
    assert store.writes[-1]["status"] == "failed"


def test_successful_implementation_is_published_only_after_independent_checks(tmp_path):
    value, container, github = executor(), Container([projection("completed", text='{"decision":"implement","summary":"Done","verification_commands":[["pass"]]}')]), GitHub()
    value._save_meta = lambda *_args: None
    value._load_meta = lambda *_args: {"attempts": []}
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    value._quiesce = lambda *_args: None
    value._bundle = lambda *_args: tmp_path / "bundle"
    outcome = value._complete(task(), run(), 7, container, Credentials(), github, BASE,
                              container.projections[0], "t3-1")
    assert outcome["status"] == "completed"
    assert github.calls == 1
    assert ("stage", ["pass"]) in container.calls


def test_failed_independent_verification_never_publishes():
    value, container, github = executor(), Container([]), GitHub()
    value._quiesce = lambda *_args: None
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    outcome = value._complete(task(), run(), 7, container, Credentials(), github, BASE,
                              {"turnItems": [{"type": "assistant_message", "runId": "t3-1", "text": '{"decision":"implement","verification_commands":[["fail-check"]]}'}]}, "t3-1")
    assert outcome["status"] == "failed"
    assert github.calls == 0


@pytest.mark.parametrize(("decision", "expected"), [("no_change", "no_change"), ("needs_decision", "needs_decision")])
def test_nonimplementation_decisions_do_not_publish(decision, expected):
    value, container, github = executor(), Container([]), GitHub()
    value._quiesce = lambda *_args: None
    value._finish = lambda _run, _fence, status, **kw: {"status": status, **kw}
    result = value._complete(task(), run(), 7, container, Credentials(), github, BASE,
                             {"turnItems": [{"type": "assistant_message", "runId": "t3-1", "text": f'{{"decision":"{decision}","summary":"Reviewed"}}'}]}, "t3-1")
    assert result["status"] == expected and github.calls == 0


def test_quota_fallback_keeps_the_same_thread_and_workspace(monkeypatch):
    def dispatch_fixture(container, run, index, project, branch, chosen, prompt, save):
        container.calls.append(("owner_dispatch", {"threadId": "thread-1", "message": prompt}))
        return "thread-1", f"t3-{index+1}"
    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", dispatch_fixture)
    value = executor()
    projections = [projection("failed", failure="usage_limit"), projection("completed", run_id="t3-2",
                  text='{"decision":"no_change","summary":"Finished after fallback"}')]
    container = Container(projections)
    saved = {"attempts": [], "thread_id": None}
    value._load_meta = lambda *_args: dict(saved)
    value._save_meta = lambda _container, update: _container.meta.update(update)
    def record(_run, _fence, _container, attempts, index, outcome, run_id, selection=None):
        attempts.append({"index": index + 1, "run_id": run_id, "status": outcome.status,
                         "quota_exhausted": outcome.quota_exhausted})
        saved["attempts"] = attempts
    value._record_attempt = record
    value._check = lambda *_args: None
    value._persist = lambda *_args, **_kwargs: None
    value._complete = lambda *_args: {"status": "no_change"}
    task_value = task(models=[model(), model("claude")])
    output = value._attempts(task_value, run(), 7, container, Credentials(), "project", GitHub(), BASE, False)
    assert output["status"] == "no_change"
    assert [call[0] for call in container.calls].count("owner_dispatch") == 2
    assert all(args["threadId"] == "thread-1" for name, args in container.calls)
    assert "preserve useful edits" in container.calls[-1][1]["message"]


def test_cancel_and_deadline_are_stops():
    store = Store("cancelled")
    with pytest.raises(_Stopped) as stopped:
        executor(store)._check(run(), 7)
    assert stopped.value.status == "cancelled"
    with pytest.raises(_Stopped) as requested:
        executor(Store("cancel_requested"))._check(run(), 7)
    assert requested.value.status == "cancelled"
    expired = run().model_copy(update={"deadline_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()})
    with pytest.raises(_Stopped) as timed:
        executor(now=lambda: datetime.now(timezone.utc).timestamp())._check(expired, 7)
    assert timed.value.status == "timed_out"


def test_recovery_uses_saved_active_attempt_without_dispatch():
    value, container = executor(), Container([projection("running")])
    value._load_meta = lambda *_args: {"attempts": [], "thread_id": "thread-1", "active_run_id": "t3-1"}
    value._wait = lambda *_args: (projection("completed"), "t3-1")
    value._record_attempt = lambda _run, _fence, _container, attempts, _index, outcome, run_id: attempts.append(
        {"run_id": run_id, "status": outcome.status, "quota_exhausted": outcome.quota_exhausted})
    value._save_meta = lambda *_args: None
    value._persist = lambda *_args, **_kwargs: None
    value._complete = lambda *_args: {"status": "no_change"}
    result = value._attempts(task(), run(), 7, container, Credentials(), "project", GitHub(), BASE, True)
    assert result["status"] == "no_change"
    assert not any(name in {"t3_thread_launch", "t3_thread_send"} for name, _ in container.calls)


def test_publication_uncertainty_maps_to_needs_verification():
    value, container = executor(), Container([])
    value._quiesce = lambda *_args: None
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    value._bundle = lambda *_args: Path("/tmp/result.bundle")
    value._finish = lambda _run, _fence, status, **kw: {"status": status, **kw}
    uncertain = GitHub({"state": "needs_verification"})
    response = '{"decision":"implement","summary":"Done","verification_commands":[["pass"]]}'
    result = value._complete(task(), run(), 7, container, Credentials(), uncertain, BASE,
                             {"turnItems": [{"type": "assistant_message", "runId": "t3-1", "text": response}]}, "t3-1")
    assert result["status"] == "needs_verification"


@pytest.mark.parametrize(("failure", "expected", "dispatches"), [("provider_error", "failed", 1), ("usage_limit", "quota_blocked", 2)])
def test_only_confirmed_quota_can_advance_the_chain(monkeypatch, failure, expected, dispatches):
    value = executor()
    container = Container([projection("failed", failure=failure),
                           projection("failed", failure=failure, run_id="t3-2")])
    metadata = {"attempts": []}
    value._load_meta = lambda *_: dict(metadata)
    value._save_meta = lambda _, changes: metadata.update(changes)
    value._quiesce = lambda *_: None
    calls = []
    def send(container, run, index, *args):
        calls.append(index)
        return "same-thread", f"t3-{index+1}"
    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", send)
    result = value._attempts(task(models=[model(), model("claude")]), run(), 7,
                             container, Credentials(), "project", GitHub(), BASE, False)
    assert result["status"] == expected
    assert len(calls) == dispatches


def test_unavailable_primary_cannot_silently_select_fallback(monkeypatch):
    value, container = executor(), Container([])
    value._load_meta = lambda *_: {"attempts": []}
    value._save_meta = lambda *_: None
    credentials = Credentials()
    credentials.unavailable = [{"provider": "codex", "sign_in_id": "codex"}]
    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", lambda *_: pytest.fail("No quota failure authorized fallback"))
    result = value._attempts(task(models=[model(), model("claude")]), run(), 7,
                             container, credentials, "project", GitHub(), BASE, False)
    assert result["status"] == "failed"


def test_run_scoped_orchestrator_replaces_the_task_model_chain(monkeypatch):
    value = executor()
    container = Container([projection("completed", text='{"decision":"no_change","summary":"done"}')])
    metadata = {"attempts": []}
    value._load_meta = lambda *_: dict(metadata)
    value._save_meta = lambda _, changes: metadata.update(changes)
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    value._quiesce = lambda *_args: None
    value._complete = lambda *_args: {"status": "no_change"}
    calls = []

    def send(container, run, index, project, branch, chosen, prompt, save):
        calls.append((index, chosen, prompt))
        return "thread-1", f"t3-{index + 1}"

    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", send)
    selected = ModelSelection(provider="claude", sign_in_id="reviewer", model="claude-selected",
                              options={"effort": "high"})
    run_value = run().model_copy(update={"orchestrator": selected, "subagent": selected})
    result = value._attempts(task(models=[model(), model("claude")]), run_value, 7,
                             container, Credentials(), "project", GitHub(), BASE, False)
    assert result["status"] == "no_change"
    assert [index for index, _, _ in calls] == [0]
    assert calls[0][1]["model"] == "claude-selected"
    assert calls[0][1]["options"] == {"effort": "high"}
    assert '{"providerInstanceId":"reviewer","model":"claude-selected","options":{"effort":"high"}}' in calls[0][2]


def test_run_scoped_quota_blocks_without_falling_back_to_task_models(monkeypatch):
    value = executor()
    container = Container([projection("failed", failure="usage_limit")])
    metadata = {"attempts": []}
    value._load_meta = lambda *_: dict(metadata)
    value._save_meta = lambda _, changes: metadata.update(changes)
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    calls = []

    def send(container, run, index, *args):
        calls.append(index)
        return "thread-1", f"t3-{index + 1}"

    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", send)
    run_value = run().model_copy(update={"orchestrator": model("codex")})
    result = value._attempts(task(models=[model(), model("claude")]), run_value, 7,
                             container, Credentials(), "project", GitHub(), BASE, False)
    assert result["status"] == "quota_blocked"
    assert calls == [0]


def test_unavailable_run_selected_orchestrator_pauses_without_substitution(monkeypatch):
    value, container = executor(), Container([])
    value._load_meta = lambda *_: {"attempts": []}
    value._save_meta = lambda *_: None
    credentials = Credentials()
    credentials.unavailable = [{"provider": "codex", "sign_in_id": "codex"}]
    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", lambda *_: pytest.fail("No fallback is authorized"))
    run_value = run().model_copy(update={"orchestrator": model("codex")})
    result = value._attempts(task(models=[model(), model("claude")]), run_value, 7,
                             container, credentials, "project", GitHub(), BASE, False)
    assert result["status"] == "needs_decision"
    assert "no substitution" in result["error"]


def test_wait_rejects_a_direct_child_on_a_different_model():
    value = executor()
    value._save_meta = lambda *_args: None
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    selected = ModelSelection(provider="claude", sign_in_id="reviewer", model="claude-selected",
                              options={"effort": "high"})
    child = {"id": "child", "providerInstanceId": "host-reviewer",
             "modelSelection": {"instanceId": "host-reviewer", "model": "other-model",
                                "options": [{"id": "effort", "value": "high"}]},
             "lineage": {"parentThreadId": "parent", "relationshipToParent": "subagent"}}
    container = Container([projection("running")], shells=[{"threads": [child]}])
    credentials = Credentials()
    credentials.selection = lambda _entry: {"instanceId": "host-reviewer",
                                            "model": "claude-selected",
                                            "options": {"effort": "high"}}
    with pytest.raises(_Stopped) as stopped:
        value._wait(container, "parent", "t3-1", run().model_copy(update={"subagent": selected}),
                    7, None, credentials)
    assert stopped.value.status == "failed"
    assert "no substitution" in stopped.value.detail


def test_completion_rejects_unverified_child_authority_before_publishing():
    import json

    value, github = executor(), GitHub()
    selected = ModelSelection(provider="claude", sign_in_id="reviewer", model="claude-selected",
                              options={"effort": "high"})
    child = {"id": "child", "providerInstanceId": "host-other",
             "modelSelection": {"instanceId": "host-other", "model": "other-model", "options": []},
             "lineage": {"parentThreadId": "parent", "relationshipToParent": "subagent"}}
    container = Container([], shells=[{"threads": [child]}])
    credentials = Credentials()
    credentials.selection = lambda _entry: {"instanceId": "host-reviewer",
                                            "model": "claude-selected",
                                            "options": {"effort": "high"}}
    value._load_meta = lambda *_: {"thread_id": "parent"}
    value._persist = lambda *_args, **_kwargs: None
    value._check = lambda *_args: None
    value._quiesce = lambda *_args: None
    final = {"decision": "implement", "summary": "Done", "verification_commands": [["pass"]]}
    result = value._complete(task(), run().model_copy(update={"subagent": selected}), 7,
                             container, credentials, github, BASE,
                             {"turnItems": [{"type": "assistant_message", "runId": "t3-1",
                                             "text": json.dumps(final)}]}, "t3-1")
    assert result["status"] == "failed"
    assert github.calls == 0
    assert ("stage", ["pass"]) not in container.calls


def test_unavailable_effective_spec_stops_run_with_needs_decision(tmp_path, monkeypatch):
    from sandbox.automation_runtime import _execute

    class RunContainer:
        def __init__(self, *_):
            self.name = "factory-automation-test"
            self.state = tmp_path / "state"
            self.workspace = tmp_path / "workspace"

        def prepare(self):
            pass

        def inspect(self):
            return None

    class RuntimeGithub:
        def __init__(self, *_):
            pass

        def open_pr_guard(self, _):
            return None

        def prepare_checkout(self, *_):
            return BASE

        def eligible_issues(self, _):
            return None

    class Checker:
        def __init__(self, *_):
            pass

        def preflight(self, *_):
            return {"readiness": {"ready": True}}

    def unavailable_spec():
        raise OSError("backend unavailable")

    store = Store()
    factory_store = SimpleNamespace(root_dir=tmp_path, db_path=tmp_path / "factory.db",
                                    get_agent_config=unavailable_spec)
    runtime = RuntimeExecutor(factory_store, store, docker_factory=RunContainer,
                              github_factory=RuntimeGithub, credentials_factory=RuntimeCredentials,
                              checker_factory=Checker)
    runtime._check = lambda *_: None
    runtime._persist = lambda *_args, **_kwargs: None
    runtime._load_meta = lambda *_: {}
    runtime._save_meta = lambda *_args, **_kwargs: None
    runtime._quiesce = lambda *_: None
    monkeypatch.setattr(_execute, "copy_resume", lambda *_: None)
    monkeypatch.setattr(_execute, "stage_task_inputs", lambda *_args, **_kwargs: None)

    result = runtime.execute(task(), run(), fence=7)
    assert result["status"] == "needs_decision"
    assert result["summary"].startswith("Needs decision:")
    assert "effective Orchestration Spec" in result["summary"]


@pytest.mark.parametrize(("status", "quota", "expected"), [("completed", False, "completed"), ("failed", True, "quota_blocked")])
def test_recovery_after_recording_final_attempt_never_starts_another_model(monkeypatch, status, quota, expected):
    value = executor()
    container = Container([projection(status, failure="usage_limit" if quota else None)])
    metadata = {"attempts": [{"run_id": "t3-1", "index": 1, "status": status, "quota_exhausted": quota}],
                "thread_id": "thread-1", "active_run_id": None, "active_index": 0, "history_count": 0}
    value._load_meta = lambda *_: dict(metadata)
    value._save_meta = lambda _, changes: metadata.update(changes)
    value._quiesce = lambda *_: None
    value._complete = lambda *_: {"status": "completed"}
    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", lambda *_: pytest.fail("Recorded terminal work must not be redispatched"))
    result = value._attempts(task(), run(), 7, container, Credentials(), "project", GitHub(), BASE, True)
    assert result["status"] == expected


def test_known_exhausted_shared_quota_skips_model_selection(monkeypatch):
    value, container = executor(), Container([])
    metadata = {"attempts": []}
    value._load_meta = lambda *_: dict(metadata)
    value._save_meta = lambda _, changes: metadata.update(changes)
    value._quiesce = lambda *_: None
    creds = Credentials()
    creds.exhausted_quotas = {("codex", "codex")}
    monkeypatch.setattr("sandbox.automation_runtime._execute.dispatch", lambda *_: pytest.fail("Exhausted shared quota must be skipped"))
    result = value._attempts(task(models=[model("codex")]), run(), 7, container, creds, "project", GitHub(), BASE, False)
    assert result["status"] == "quota_blocked"
    assert metadata["attempts"][0]["failure_code"] == "shared_quota_exhausted"
