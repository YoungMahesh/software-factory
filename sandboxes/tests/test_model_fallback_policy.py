"""Behavioral coverage of eligibility, saved sequences, quota recovery, and restart safety."""
from copy import deepcopy
import json
from datetime import datetime, timezone

import pytest

from sandbox.model_fallback import Choice, EnrollmentRequest, Policy, resolve_sequence
from sandbox.model_fallback._models import Rule
from shared.model_fallback.policy import decide, eligible, normalized
from shared.model_fallback.state import Store
from shared.model_fallback.worker import configure, tick

NOW = 1_800_000_000


def selection(instance="a", model="primary"):
    return {"instanceId": instance, "model": model, "options": {}}


def provider(instance, model):
    return {"instance_id": instance, "provider": "codex", "enabled": True, "installed": True, "ready": True,
            "quota_identity": instance, "models": [{"slug": model, "capabilities": {"optionDescriptors": []}}]}


def thread(**changes):
    return {"id": "thread", "latestRunId": "run-1", "modelSelection": selection(), "status": "failed",
            "lastErrorClass": "usage_limit", "usageLimitResetAt": "2027-01-15T09:00:00Z", **changes}


def setup_store(tmp_path, choices=None):
    store = Store(tmp_path / "runtime.sqlite")
    state = configure(store, "sandbox", {"thread_id": "thread", "origin": selection(),
                      "sequence": choices or [selection("b", "secondary"), selection("c", "third")]})
    return store, state


@pytest.mark.parametrize("change", [
    {"archivedAt": "now"}, {"deletedAt": "now"}, {"settledOverride": "settled"},
    {"pendingRuntimeRequest": {"kind": "approval"}}, {"pendingRuntimeRequest": {"kind": "user_input"}},
    {"blockedOnThreadWait": True}, {"status": "waiting"},
    {"lineage": {"relationshipToParent": "subagent"}},
])
def test_waiting_settled_and_delegated_conversations_are_not_imported(change):
    assert not eligible(thread(**change))


@pytest.mark.parametrize("status", ["running", "idle", "completed", "failed"])
def test_nonsettled_quota_limited_and_forked_conversations_are_eligible(status):
    assert eligible(thread(status=status, lineage={"parentThreadId": "parent", "relationshipToParent": "fork"}))


def test_rules_are_frozen_per_enrollment_and_do_not_follow_other_rules():
    b = Choice(provider="codex", instance_id="b", model="secondary")
    c = Choice(provider="codex", instance_id="c", model="third")
    policy = Policy(enabled=True, rules=[Rule(provider="codex", model="primary", sequence=[b, c]),
                                        Rule(provider="codex", model="secondary", sequence=[c])])
    sequence = resolve_sequence(EnrollmentRequest(), policy, "codex", "primary")
    policy.rules[0].sequence = [c]
    assert sequence == [b, c]
    assert resolve_sequence(EnrollmentRequest(mode="off"), policy, "codex", "primary") == []


def test_duplicate_and_empty_custom_rules_are_rejected():
    with pytest.raises(ValueError):
        EnrollmentRequest(mode="custom")
    with pytest.raises(ValueError):
        Rule(provider="codex", model="primary", sequence=[Choice(provider="codex", instance_id="a", model="x")] * 2)


def test_unknown_quota_gets_one_guarded_attempt_and_sequence_advances(tmp_path):
    store, state = setup_store(tmp_path)
    providers = [provider("a", "primary"), provider("b", "secondary"), provider("c", "third")]
    assert decide(state, thread(), providers, NOW) == selection("b", "secondary")
    state["current"] = selection("b", "secondary")
    next_thread = thread(latestRunId="run-2", modelSelection=selection("b", "secondary"))
    assert decide(state, next_thread, providers, NOW) == selection("c", "third")


def test_manual_model_change_pauses_without_overriding(tmp_path):
    _, state = setup_store(tmp_path)
    assert decide(state, thread(modelSelection=selection("b", "secondary")), [], NOW) is None
    assert not state["enabled"] and "manually" in state["reason"]


@pytest.mark.parametrize("changes", [{"lastErrorClass": "provider_error"}, {"status": "interrupted"},
                                      {"pendingRuntimeRequest": {"kind": "approval"}}])
def test_nonquota_failures_and_manual_waits_do_not_trigger_switches(tmp_path, changes):
    _, state = setup_store(tmp_path)
    assert decide(state, thread(**changes), [provider("b", "secondary")], NOW) is None


def test_shared_provider_account_is_not_an_independent_allowance(tmp_path):
    _, state = setup_store(tmp_path, [selection("b", "secondary")])
    providers = [provider("a", "primary"), provider("b", "secondary")]
    for p in providers:
        p["quota_identity"] = "same-subscription"
    assert decide(state, thread(usageLimitResetAt=None), providers, NOW) is None
    assert state["status"] == "paused"


def test_all_exhausted_wait_for_reset_and_unknown_reset_stays_paused(tmp_path):
    _, state = setup_store(tmp_path, [selection("b", "secondary")])
    providers = [provider("a", "primary"), provider("b", "secondary")]
    future = datetime.fromtimestamp(NOW + 300, timezone.utc).isoformat()
    state["blocked"] = {'b:secondary': {"reset": NOW + 100, "identity": "b"}}
    assert decide(state, thread(usageLimitResetAt=future), providers, NOW) is None
    assert state["status"] == "waiting_reset" and state["reset_at"] == NOW + 100
    assert decide(state, thread(usageLimitResetAt=future), providers, NOW + 101) == selection("b", "secondary")


def test_worker_cancels_native_recovery_and_binds_continuation_to_source(tmp_path):
    store, _ = setup_store(tmp_path)
    limited = thread(limitRecovery={"autoResume": True})
    snapshot = {"threads": [limited], "providers": [provider("a", "primary"), provider("b", "secondary")]}
    commands = []
    def rpc(request):
        if request["action"] == "inspect": return deepcopy(snapshot)
        commands.append(request["command"])
        return {"sequence": 5}
    tick(store, "sandbox", rpc, NOW)
    assert [c["type"] for c in commands] == ["thread.metadata.update", "message.dispatch"]
    assert commands[0]["limitRecovery"]["autoResume"] is False
    assert commands[1]["manualContinuationOfRunId"] == "run-1"
    assert commands[1]["modelSelection"] == selection("b", "secondary")
    assert commands[1]["text"] == "" and commands[1]["dispatchMode"] == {"type": "start_immediately"}


def test_worker_detects_intervening_manual_activity_without_dispatch(tmp_path):
    store, _ = setup_store(tmp_path)
    reads = 0
    def rpc(request):
        nonlocal reads
        assert request["action"] == "inspect", "Must not dispatch into a changed conversation"
        reads += 1
        return {"threads": [thread(latestRunId="run-1" if reads == 1 else "run-user")],
                "providers": [provider("a", "primary"), provider("b", "secondary")]}
    tick(store, "sandbox", rpc, NOW)
    assert not store.get("sandbox", "thread")["enabled"]


def test_crash_after_possible_dispatch_is_not_replayed_and_snapshot_owner_isolated(tmp_path):
    store, state = setup_store(tmp_path)
    state.update(in_flight=True, target=selection("b", "secondary"), observed_run="run-1")
    store.save("sandbox", state)
    def rpc(request):
        if request["action"] == "projection":
            return {"runs": []}
        assert request["action"] == "inspect"
        return {"threads": [thread()], "providers": []}
    tick(Store(store.path), "sandbox", rpc, NOW)
    assert store.get("sandbox", "thread")["enabled"] is False
    assert Store(store.path).list("new-snapshot-sandbox") == []


def test_apply_generation_fences_stale_worker_writes(tmp_path):
    store, state = setup_store(tmp_path)
    old = state["generation"]
    configure(store, "sandbox", {"thread_id": "thread", "origin": selection(), "sequence": []})
    assert not store.save("sandbox", state, expected_generation=old)
    assert not store.get("sandbox", "thread")["enabled"]


@pytest.mark.parametrize("changes", [
    {"latestRunStopRequested": True}, {"blockedOnThreadWait": True},
    {"pendingBackgroundTasks": [{"taskId": "task", "kind": "command"}]},
    {"hasActionableProposedPlan": True}, {"archivedAt": "now"}, {"deletedAt": "now"},
    {"status": "waiting"}, {"lastErrorClass": "provider_error"},
])
def test_final_check_rejects_new_stop_wait_or_error_markers_before_dispatch(tmp_path, changes):
    store, _ = setup_store(tmp_path)
    reads = 0
    def rpc(request):
        nonlocal reads
        assert request["action"] == "inspect", "Must not resume after fresh stop/wait markers"
        reads += 1
        return {"threads": [thread(**(changes if reads > 1 else {}))],
                "providers": [provider("a", "primary"), provider("b", "secondary")]}
    tick(store, "sandbox", rpc, NOW)
    assert reads == 2
    assert store.get("sandbox", "thread")["enabled"] is False


def test_reset_beyond_sandbox_lifetime_pauses_once_without_looping(tmp_path):
    store = Store(tmp_path / "runtime.sqlite")
    state = configure(store, "sandbox", {
        "thread_id": "thread", "origin": selection(),
        "sequence": [selection("b", "secondary")], "expires_at": NOW + 60,
    })
    state["blocked"] = {"b:secondary": {"reset": NOW + 300, "identity": "b"}}
    store.save("sandbox", state)
    future = datetime.fromtimestamp(NOW + 300, timezone.utc).isoformat()
    snapshot = {"threads": [thread(usageLimitResetAt=future)], "providers": [provider("a", "primary"), provider("b", "secondary")]}

    tick(store, "sandbox", lambda req: deepcopy(snapshot), NOW)
    paused = store.get("sandbox", "thread")
    assert paused["enabled"] is False and paused["status"] == "paused"
    history_len = len(paused["history"])

    tick(store, "sandbox", lambda req: (_ for _ in ()).throw(AssertionError("Disabled enrollment must not inspect")), NOW + 15)
    assert len(store.get("sandbox", "thread")["history"]) == history_len


def test_available_candidate_clears_stale_reset_and_continues(tmp_path):
    store = Store(tmp_path / "runtime.sqlite")
    state = configure(store, "sandbox", {
        "thread_id": "thread", "origin": selection(),
        "sequence": [selection("b", "secondary")], "expires_at": NOW + 60,
    })
    state["reset_at"] = NOW + 300
    store.save("sandbox", state)
    snapshot = {"threads": [thread()], "providers": [provider("a", "primary"), provider("b", "secondary")]}
    commands = []

    def rpc(req):
        if req["action"] == "inspect":
            return deepcopy(snapshot)
        commands.append(req["command"])
        return {"sequence": 1}

    tick(store, "sandbox", rpc, NOW)
    assert [c["type"] for c in commands] == ["message.dispatch"]
    updated = store.get("sandbox", "thread")
    assert updated["current"] == selection("b", "secondary")
    assert "reset_at" not in updated
