"""Operator questions, durability, paused budget, and re-verification sessions."""

from __future__ import annotations

from datetime import timedelta

from issue_rounds_support import (
    MODEL,
    NOW,
    OTHER_MODEL,
    QUESTIONS,
    answer,
    awaiting,
    client_for,
    findings_for,
    handler_for,
    service_for,
    start,
)
from sandbox.issue_workspace import VerificationRound
from sandbox.issue_workspace._store import IssueWorkspaceStore


def test_operator_questions_require_ready_findings_and_are_preserved_with_replies(
    tmp_path,
):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session, _round = awaiting(client, store, QUESTIONS)
    url = f"/api/issue-workspace/sessions/{session['id']}/questions"

    while_awaiting = client.post(url, json={"text": "Challenge this finding"})
    assert while_awaiting.status_code == 409
    assert "round" in while_awaiting.json()["detail"].lower()

    answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "yes"},
        ],
    )
    store.update_session(
        session["id"],
        state="ready",
        findings=findings_for(2),
        finished_at="2026-12-07T12:05:00Z",
        deadline_at=None,
        remaining_seconds=500,
        continue_pending=False,
        pending_round=None,
    )

    empty = client.post(url, json={"text": "   "})
    asked = client.post(url, json={"text": "Does the existing test cover this?"})

    assert empty.status_code == 409
    assert asked.status_code == 200
    queued = asked.json()
    assert queued["state"] == "queued"
    assert queued["continue_pending"] is True
    assert queued["pending_question_id"]
    assert queued["operator_questions"][0]["text"] == (
        "Does the existing test cover this?"
    )
    assert queued["operator_questions"][0]["state"] == "queued"
    assert queued["finished_at"] is None
    assert queued["deadline_at"] is None

    store.update_session(
        session["id"],
        state="ready",
        continue_pending=False,
        pending_question_id=None,
        operator_questions=[
            {
                **queued["operator_questions"][0],
                "state": "answered",
                "reply": "The test covers round history.",
                "answered_at": "2026-12-07T12:06:00Z",
            }
        ],
        finished_at="2026-12-07T12:06:00Z",
    )

    reopened = IssueWorkspaceStore(
        tmp_path / "factory.db", clock=lambda: NOW.timestamp()
    ).require(session["id"])
    assert reopened.operator_questions[0].reply == "The test covers round history."
    assert reopened.state == "ready"


def test_round_state_and_runtime_identity_survive_store_reopen(tmp_path):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session, _round = awaiting(client, store, QUESTIONS)
    answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "yes"},
        ],
    )

    reopened = IssueWorkspaceStore(
        tmp_path / "factory.db", clock=lambda: NOW.timestamp()
    ).require(session["id"])

    assert reopened.rounds[0].state == "submitted"
    assert reopened.rounds[0].questions[1].answer.text == QUESTIONS[1][1]
    assert reopened.thread_id == "t" * 32
    assert reopened.container_id == "factory-automation-" + session["id"]
    assert reopened.workspace_path == f"/workspace/{session['id']}"
    assert reopened.continue_pending is True
    assert reopened.pending_round == 1
    assert reopened.remaining_seconds == 600


def test_paused_budget_releases_the_host_slot_and_claim_reacquires_it(tmp_path):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session = start(client).json()
    automations = store.automations

    claimed, fence = store.claim_queued("worker", NOW)
    assert claimed.id == session["id"]
    findings = findings_for(1, QUESTIONS[0:1])
    store.update_session(
        session["id"],
        fence=fence,
        state="awaiting_answers",
        findings=findings,
        rounds=[
            VerificationRound(
                index=1,
                state="awaiting",
                questions=findings.questions,
                findings=findings.model_copy(update={"questions": []}),
            )
        ],
        remaining_seconds=120,
        deadline_at=None,
    )
    assert store.release(session["id"], fence) is True
    assert automations.claim_host_lease("other", "other", NOW.timestamp()) is not None

    answer(
        client,
        session["id"],
        1,
        [{"question_id": "r1-1", "mode": "yes"}],
    )
    claimed_at = NOW + timedelta(seconds=900)
    reacquired, new_fence = store.claim_queued("worker-two", claimed_at)

    assert reacquired is not None and new_fence > fence
    assert reacquired.state == "preparing"
    assert reacquired.remaining_seconds == 120
    assert reacquired.deadline_at == (claimed_at + timedelta(seconds=120)).isoformat()
    assert store.assert_fence(session["id"], new_fence) is None


def test_a_terminal_session_is_history_and_a_new_model_starts_a_new_session(tmp_path):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session, _round = awaiting(client, store, QUESTIONS[0:1])
    waiting = start(client)
    assert waiting.json()["id"] == session["id"]

    store.update_session(
        session["id"],
        state="ready",
        finished_at="2026-12-07T12:05:00Z",
        deadline_at=None,
        continue_pending=False,
        pending_round=None,
    )
    re_verify = start(client, OTHER_MODEL)

    assert re_verify.status_code == 200
    fresh = re_verify.json()
    assert fresh["id"] != session["id"]
    assert fresh["model"] == OTHER_MODEL
    assert fresh["state"] == "queued"
    assert store.require(session["id"]).state == "ready"
    listed = client.get(
        "/api/issue-workspace/sessions",
        params={"repo": "widgets", "number": 9},
    )
    assert listed.json()["id"] == fresh["id"]


def test_paused_decision_states_also_allow_a_fresh_model_session(tmp_path):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session = start(client).json()
    store.update_session(
        session["id"],
        state="needs_decision",
        error="The selected Provider Sign-in is unavailable; choose another Sign-in",
    )

    fresh = start(client, OTHER_MODEL)

    assert fresh.status_code == 200
    assert fresh.json()["id"] != session["id"]
    assert fresh.json()["model"]["model"] == "claude-verification"
    assert store.require(session["id"]).state == "needs_decision"


def test_starting_a_verifying_session_with_a_different_model_still_returns_it(
    tmp_path,
):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session = start(client).json()
    claimed, _fence = store.claim_queued("worker", NOW)
    store.update_session(session["id"], state="verifying", thread_id="t" * 32)

    again = start(client, OTHER_MODEL)

    assert again.status_code == 200
    assert again.json()["id"] == claimed.id
    assert again.json()["model"] == MODEL
