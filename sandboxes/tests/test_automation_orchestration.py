from __future__ import annotations

from types import SimpleNamespace

from sandbox.automation_runtime._orchestration import build_snapshot, parse_plan


def _thread(
    thread_id,
    title,
    status,
    *,
    parent=None,
    provider="codex",
    model="gpt-6.2-sol",
    **extra,
):
    row = {
        "id": thread_id,
        "title": title,
        "status": status,
        "providerInstanceId": provider,
        "modelSelection": {"instanceId": provider, "model": model},
        "lineage": (
            {"parentThreadId": parent, "relationshipToParent": "subagent"}
            if parent
            else {}
        ),
        "createdAt": "2026-12-05T12:01:00Z",
        "updatedAt": "2026-12-05T12:04:00Z",
    }
    row.update(extra)
    return row


def _plan(*subtasks):
    return {"subtasks": list(subtasks)}


def _projection(plan=None):
    items = []
    if plan is not None:
        import json

        items.append(
            {
                "type": "assistant_message",
                "text": f"Plan:\n```json\n{json.dumps(plan)}\n```",
            }
        )
    items.append(
        {
            "type": "assistant_message",
            "text": '{"decision":"implement","summary":"Done","verification_commands":[["true"]]}',
        }
    )
    return {"turnItems": items}


def test_plan_creates_phase_roles_and_dependency_metadata():
    run = SimpleNamespace(status="running", orchestration=None)
    shell = {
        "threads": [
            _thread("thread-orc", "Automation run", "running", provider="codex"),
            _thread(
                "thread-map",
                "Map the dual-write path",
                "completed",
                parent="thread-orc",
                provider="claudeAgent",
                model="claude-haiku-5-5",
            ),
            _thread("thread-move", "Move authority", "running", parent="thread-orc"),
        ]
    }
    plan = _plan(
        {
            "id": "map",
            "title": "Map the dual-write path",
            "phase": "discover",
            "depends_on": [],
            "role": "Lookup",
        },
        {
            "id": "move",
            "title": "Move authority",
            "phase": "implement",
            "depends_on": ["map"],
            "role": "Default",
        },
    )

    snapshot = build_snapshot(shell, run, "thread-orc", _projection(plan))

    assert snapshot["orchestrator"]["thread_id"] == "thread-orc"
    assert snapshot["orchestrator"]["model"] == "gpt-6.2-sol"
    assert [row["title"] for row in snapshot["subtasks"]] == [
        "Map the dual-write path",
        "Move authority",
    ]
    assert snapshot["subtasks"][0]["phase"] == "discover"
    assert snapshot["subtasks"][0]["role"] == "Lookup"
    assert snapshot["subtasks"][0]["status"] == "done"
    assert snapshot["subtasks"][1]["phase"] == "implement"
    assert snapshot["subtasks"][1]["depends_on"] == ["map"]
    assert snapshot["subtasks"][1]["status"] == "running"
    assert any(
        "Published a plan with 2 subtasks" in event["text"]
        for event in snapshot["events"]
    )
    assert any(
        "Delegated" in event["text"] and "Map the dual-write path" in event["text"]
        for event in snapshot["events"]
    )


def test_no_plan_keeps_thread_status_without_inventing_phases():
    run = SimpleNamespace(status="running", orchestration=None)
    shell = {
        "threads": [
            _thread("thread-orc", "Automation run", "running"),
            _thread(
                "thread-map",
                "Map the dual-write path",
                "completed",
                parent="thread-orc",
            ),
            _thread("thread-move", "Move authority", "running", parent="thread-orc"),
        ]
    }

    snapshot = build_snapshot(shell, run, "thread-orc", _projection())

    assert [row["phase"] for row in snapshot["subtasks"]] == [None, None]
    assert [row["status"] for row in snapshot["subtasks"]] == ["done", "running"]


def test_planned_rows_appear_queued_before_delegation():
    run = SimpleNamespace(status="running", orchestration=None)
    shell = {"threads": [_thread("thread-orc", "Automation run", "running")]}
    plan = _plan(
        {
            "id": "map",
            "title": "Map the dual-write path",
            "phase": "discover",
            "role": "Lookup",
        },
        {
            "id": "verify",
            "title": "Verify one write",
            "phase": "verify",
            "role": "Reviewer",
        },
    )

    snapshot = build_snapshot(shell, run, "thread-orc", _projection(plan))

    assert [row["status"] for row in snapshot["subtasks"]] == ["queued", "queued"]
    assert [row["phase"] for row in snapshot["subtasks"]] == ["discover", "verify"]


def test_projection_reports_actual_runtime_models_not_the_run_selection():
    from sandbox.automations._models import ModelSelection

    selected = ModelSelection(provider="claude", sign_in_id="reviewer",
                              model="claude-selected", options={"effort": "high"})
    run = SimpleNamespace(status="running", orchestration=None, subagent=selected)
    shell = {
        "threads": [
            _thread("thread-orc", "Automation run", "running", provider="codex",
                    model="gpt-actual-orchestrator"),
            _thread("thread-child", "Inspect the projection", "running", parent="thread-orc",
                    provider="claudeAgent", model="claude-actual-child"),
        ]
    }

    snapshot = build_snapshot(shell, run, "thread-orc", _projection())

    assert snapshot["orchestrator"]["model"] == "gpt-actual-orchestrator"
    assert snapshot["subtasks"][0]["model"] == "claude-actual-child"


def test_previous_events_survive_and_status_changes_append_one_event():
    previous = {
        "events": [
            {
                "at": "2026-12-05T12:01:00Z",
                "kind": "spawn",
                "actor": "Orchestrator",
                "text": "Started.",
            }
        ],
        "subtasks": [{"id": "thread-move", "status": "running"}],
        "plan": None,
    }
    run = SimpleNamespace(status="running", orchestration=previous)
    shell = {
        "threads": [
            _thread("thread-orc", "Automation run", "running"),
            _thread("thread-move", "Move authority", "completed", parent="thread-orc"),
        ]
    }

    snapshot = build_snapshot(shell, run, "thread-orc", _projection())

    assert snapshot["events"][0]["text"] == "Started."
    assert any(
        event["kind"] == "complete" and event["thread_id"] == "thread-move"
        for event in snapshot["events"]
    )


def test_parse_plan_ignores_the_final_decision_and_finds_a_bare_object():
    projection = {
        "turnItems": [
            {
                "type": "assistant_message",
                "text": 'Here is the plan {"subtasks":[{"title":"Inspect"}]} before delegating.',
            },
            {
                "type": "assistant_message",
                "text": '{"decision":"no_change","summary":"Done"}',
            },
        ]
    }
    plan = parse_plan(projection)
    assert plan is not None
    assert plan["subtasks"][0]["title"] == "Inspect"


class _FakeContainer:
    def __init__(self, shells, projections):
        self.shells = list(shells)
        self.projections = list(projections)
        self.calls = []

    def threads(self):
        return self.shells.pop(0)

    def projection(self, _thread_id):
        return self.projections.pop(0)

    def control(self, **request):
        self.calls.append(request)
        return {}


class _FakeExecutor:
    def __init__(self):
        self.saved = []

    @staticmethod
    def _remaining(_run):
        return 60

    @staticmethod
    def sleep(_seconds):
        return None

    @staticmethod
    def _check(_run, _fence):
        return None

    def _save_meta(self, _container, value):
        self.saved.append(value)


def test_terminal_parent_waits_for_children_and_continues_once():
    from sandbox.automation_runtime._orchestration import handle_terminal
    from sandbox.automation_runtime._state import request_id

    run = SimpleNamespace(id="a" * 32, status="running")
    orchestrator = _thread("thread-orc", "Automation run", "completed")
    active_child = _thread("thread-child", "Inspect the projection", "starting", parent="thread-orc")
    done_child = _thread("thread-child", "Inspect the projection", "completed", parent="thread-orc")
    message_id = request_id(run.id, 1, "orchestration-continuation")
    old_projection = {
        "runs": [{"id": "t3-old", "status": "completed"}],
        "turnItems": [{"type": "assistant_message", "runId": "t3-old", "text": "Waiting for the subagent."}],
        "runtimeRequests": [],
    }
    new_projection = {
        "runs": [{"id": "t3-new", "status": "running", "userMessageId": message_id}],
        "turnItems": [],
        "runtimeRequests": [],
    }
    container = _FakeContainer(
        shells=[
            {"threads": [orchestrator, active_child]},
            {"threads": [orchestrator, done_child]},
        ],
        projections=[old_projection, old_projection, old_projection, old_projection, new_projection],
    )
    executor = _FakeExecutor()
    outcome = SimpleNamespace(status="completed", needs_input=False)

    result, run_id, again = handle_terminal(
        executor, container, run, "thread-orc", "t3-old", old_projection, outcome, 1,
        {"instanceId": "codex", "model": "gpt-6.2-sol"}, 0,
    )

    assert again is True
    assert run_id == "t3-new"
    assert result is new_projection
    assert container.calls and container.calls[0]["payload"]["type"] == "message.dispatch"
    assert executor.saved == [{"active_run_id": "t3-new"}]
