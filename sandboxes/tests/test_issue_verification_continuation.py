"""Verification continuation: same thread, paused budget, and operator questions."""

from __future__ import annotations

import json
from datetime import timedelta

from issue_verification_executor_support import NOW, READY, ROUND_ONE, Harness


def test_questions_pause_with_runtime_identity_and_budget(tmp_path):
    harness = Harness(tmp_path)

    updates = harness.run(ROUND_ONE)

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "awaiting_answers"
    assert session.state == "awaiting_answers"
    assert session.thread_id == harness.docker.threads[0]
    assert session.container_id == harness.docker.name
    assert session.workspace_path == str(harness.docker.workspace)
    assert session.baseline.commit == "b" * 40
    assert session.remaining_seconds and session.remaining_seconds > 0
    assert session.deadline_at is None
    assert session.finished_at is None
    assert session.rounds[0].state == "awaiting"
    assert session.rounds[0].questions[0].answer is None
    assert harness.docker.removed is False
    assert harness.docker.stopped is True
    assert harness.store.release(session.id, harness.fence) is True
    assert (
        harness.automations.claim_host_lease("other", "other", NOW.timestamp())
        is not None
    )


def test_answers_continue_the_same_thread_without_repreparing(tmp_path):
    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)
    thread_id = harness.docker.threads[0]
    first_message = harness.docker.message_id
    assert harness.baseline.calls == 1
    harness.store.submit_answers(
        harness.session.id,
        1,
        [{"question_id": "r1-1", "mode": "yes"}],
    )
    harness.docker.control_calls.clear()
    harness.docker.stage_calls.clear()
    harness.docker.assistant = json.dumps(READY)
    harness.claim_next(at=NOW + timedelta(minutes=2))

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    dispatches = harness.dispatch_calls()
    assert updates["state"] == "ready"
    assert session.state == "ready"
    assert session.findings.summary.startswith("The answers confirm")
    assert session.thread_id == thread_id
    assert session.continue_pending is False
    assert session.pending_round is None
    assert len(dispatches) == 1
    assert dispatches[0]["payload"]["threadId"] == thread_id
    assert dispatches[0]["payload"]["messageId"] != first_message
    assert harness.thread_creates() == []
    assert harness.baseline.calls == 1
    assert harness.docker.stage_calls == []
    assert harness.docker.resume_calls == 1
    assert session.rounds[0].state == "submitted"
    assert session.rounds[0].questions[0].answer.text == (
        "Yes, remove it in the update"
    )


def test_continuation_questions_open_the_next_round_and_pause_again(tmp_path):
    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)
    harness.store.submit_answers(
        harness.session.id, 1, [{"question_id": "r1-1", "mode": "yes"}]
    )
    harness.claim_next(at=NOW + timedelta(minutes=2))
    second = {
        **READY,
        "summary": "One more decision is needed",
        "evidence": [{"file": "src/second.py", "lines": "3-9"}],
        "questions": [
            {"text": "Keep the shim?", "recommended_answer": "Yes, for one release"}
        ],
    }
    harness.docker.assistant = json.dumps(second)

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "awaiting_answers"
    assert [row.index for row in session.rounds] == [1, 2]
    assert [row.state for row in session.rounds] == ["submitted", "awaiting"]
    assert session.rounds[1].questions[0].id == "r2-1"
    assert session.rounds[1].questions[0].recommended_answer == ("Yes, for one release")
    assert session.rounds[1].findings.evidence[0].file == "src/second.py"
    assert session.rounds[0].findings.summary == ROUND_ONE["summary"]
    assert session.remaining_seconds == 90 * 60
    assert harness.docker.removed is False


def test_repeating_a_continuation_reuses_the_same_message_and_thread(tmp_path):
    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)
    harness.store.submit_answers(
        harness.session.id, 1, [{"question_id": "r1-1", "mode": "yes"}]
    )
    harness.claim_next(at=NOW + timedelta(minutes=2))
    harness.docker.assistant = json.dumps(READY)
    harness.run()
    first_message = harness.docker.message_id

    # Simulate a worker that crashed after T3 accepted the continuation but before
    # the verdict was persisted: recovery requeues the same submitted round.
    harness.store.update_session(
        harness.session.id,
        state="queued",
        continue_pending=True,
        pending_round=1,
        deadline_at=None,
        remaining_seconds=400,
        finished_at=None,
    )
    harness.claim_next(at=NOW + timedelta(minutes=3))
    harness.docker.control_calls.clear()
    harness.run()

    dispatches = harness.dispatch_calls()
    assert len(dispatches) == 1
    assert dispatches[0]["payload"]["messageId"] == first_message
    assert harness.thread_creates() == []
    assert harness.store.get(harness.session.id).state == "ready"


def test_operator_question_from_ready_resumes_the_same_thread(tmp_path):
    harness = Harness(tmp_path)
    harness.run(READY)
    session = harness.store.get(harness.session.id)
    thread_id = session.thread_id
    harness.store.ask_question(session.id, "Does the test cover this?")
    harness.claim_next(at=NOW + timedelta(minutes=2))
    harness.docker.control_calls.clear()
    harness.docker.assistant = json.dumps(READY)

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    dispatches = harness.dispatch_calls()
    assert updates["state"] == "ready"
    assert session.thread_id == thread_id
    assert len(dispatches) == 1
    assert dispatches[0]["payload"]["threadId"] == thread_id
    assert "Does the test cover this?" in dispatches[0]["payload"]["text"]
    assert harness.thread_creates() == []
    assert session.operator_questions[0].state == "answered"
    assert session.operator_questions[0].reply.startswith("The answers confirm")
    assert session.continue_pending is False
    assert session.pending_question_id is None
    assert harness.baseline.calls == 1


def test_operator_question_can_open_the_next_round(tmp_path):
    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)
    harness.store.submit_answers(
        harness.session.id, 1, [{"question_id": "r1-1", "mode": "yes"}]
    )
    harness.claim_next(at=NOW + timedelta(minutes=2))
    harness.docker.assistant = json.dumps(READY)
    harness.run()
    harness.store.ask_question(harness.session.id, "Does this cover the edge case?")
    harness.claim_next(at=NOW + timedelta(minutes=4))
    harness.docker.assistant = json.dumps(
        {
            **READY,
            "summary": "The edge case needs one more decision",
            "questions": [
                {"text": "Add a regression test?", "recommended_answer": "Yes, add it"}
            ],
        }
    )
    harness.docker.control_calls.clear()
    harness.docker.removed = False

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "awaiting_answers"
    assert [row.index for row in session.rounds] == [1, 2]
    assert [row.state for row in session.rounds] == ["submitted", "awaiting"]
    assert session.rounds[1].questions[0].id == "r2-1"
    assert session.operator_questions[0].state == "answered"
    assert session.operator_questions[0].reply == (
        "The edge case needs one more decision"
    )
    assert session.pending_question_id is None
    assert harness.thread_creates() == []
    assert harness.docker.removed is False
