"""Verification restart recovery: reconnect, reuse, and honest interruption states."""

from __future__ import annotations

import json
from datetime import timedelta

from issue_verification_executor_support import (
    NOW,
    READY,
    ROUND_ONE,
    Harness,
)
from sandbox.issue_workspace import SessionConflict, VerificationBaseline


def test_restart_mid_verification_reconnects_instead_of_recloning(tmp_path):
    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)  # pauses awaiting answers, workspace now populated
    session = harness.store.get(harness.session.id)
    thread_id = session.thread_id
    harness.store.update_session(
        session.id,
        state="verifying",
        continue_pending=False,
        pending_round=None,
        remaining_seconds=None,
        deadline_at=(NOW + timedelta(minutes=5)).isoformat(),
    )

    recovered = harness.store.recover_incomplete()
    reclaimed = harness.claim_next(at=NOW + timedelta(minutes=1))
    harness.docker.control_calls.clear()
    harness.docker.assistant = json.dumps(READY)

    updates = harness.run()

    assert recovered == 1
    assert reclaimed.state == "preparing"
    assert reclaimed.remaining_seconds == 300
    assert harness.baseline.calls == 1, "recovery must not re-clone the baseline"
    assert updates["state"] == "ready"
    assert harness.store.get(session.id).thread_id == thread_id
    assert [row["payload"]["type"] for row in harness.docker.control_calls] == [
        "thread.create",
        "message.dispatch",
    ]


def test_recovery_with_existing_workspace_reuses_the_recorded_commit(tmp_path):
    harness = Harness(tmp_path)
    workspace = harness.docker.workspace
    workspace.mkdir(parents=True)
    (workspace / "src").mkdir()
    (workspace / "src" / "app.py").write_text("def app(): pass\n")
    harness.store.update_session(
        harness.session.id,
        state="verifying",
        baseline=VerificationBaseline(
            commit="b" * 40, verified_at="2026-12-07T01:00:00Z"
        ),
        deadline_at=(NOW + timedelta(minutes=5)).isoformat(),
    )
    harness.docker.git_head = "b" * 40
    harness.store.recover_incomplete()
    harness.claim_next(at=NOW + timedelta(minutes=1))
    harness.docker.assistant = json.dumps(READY)

    updates = harness.run()

    assert updates["state"] == "ready"
    assert harness.baseline.calls == 0
    assert harness.docker.stage_calls[0][:3] == ["git", "-C", "/workspace"]
    assert any(
        row[:2] == ["repo-bootstrap", "--directory"]
        for row in harness.docker.stage_calls
    )


def test_unverifiable_interrupted_workspace_pauses_honestly(tmp_path):
    harness = Harness(tmp_path)
    workspace = harness.docker.workspace
    workspace.mkdir(parents=True)
    (workspace / "leftover.txt").write_text("partial\n")
    harness.store.update_session(
        harness.session.id,
        state="verifying",
        baseline=VerificationBaseline(
            commit="b" * 40, verified_at="2026-12-07T01:00:00Z"
        ),
        deadline_at=(NOW + timedelta(minutes=5)).isoformat(),
    )
    harness.store.recover_incomplete()
    harness.claim_next(at=NOW + timedelta(minutes=1))

    updates = harness.run()

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "needs_decision"
    assert session.findings is None
    assert "workspace" in session.error.lower()
    assert harness.baseline.calls == 0
    assert harness.docker.started is False


def test_missing_saved_workspace_pauses_honestly_instead_of_using_an_empty_checkout(
    tmp_path,
):
    import shutil

    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)
    for child in harness.docker.workspace.iterdir():
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    harness.store.update_session(
        harness.session.id,
        state="verifying",
        continue_pending=True,
        pending_round=1,
        deadline_at=(NOW + timedelta(minutes=5)).isoformat(),
    )
    harness.store.recover_incomplete()
    harness.claim_next(at=NOW + timedelta(minutes=1))
    harness.docker.control_calls.clear()

    updates = harness.run(READY)

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "needs_decision"
    assert session.findings.summary == ROUND_ONE["summary"]
    assert "workspace" in session.error.lower()
    assert harness.docker.control_calls == []
    assert harness.baseline.calls == 1


def test_bootstrap_failure_is_a_preparation_error(tmp_path):
    harness = Harness(tmp_path)
    harness.docker.stage_returncode = 1

    updates = harness.run(READY)

    session = harness.store.get(harness.session.id)
    assert updates["state"] == "failed"
    assert session.failure_stage == "preparation"
    assert "Repository dependency preparation failed" in session.error
    assert harness.docker.started is False


def test_same_fence_is_required_for_continuation_writes(tmp_path):
    harness = Harness(tmp_path)
    harness.run(ROUND_ONE)
    harness.store.submit_answers(
        harness.session.id, 1, [{"question_id": "r1-1", "mode": "yes"}]
    )
    harness.claim_next(at=NOW + timedelta(minutes=2))
    harness.store.update_session(
        harness.session.id, state="queued", continue_pending=True, pending_round=1
    )

    # Another worker taking a newer fence invalidates this worker's continuation.
    harness.store.release(harness.session.id, harness.fence)
    newer = harness.automations.claim_host_lease(
        "another", "another", (NOW + timedelta(minutes=3)).timestamp()
    )
    assert newer is not None
    try:
        harness.executor.execute(harness.session, fence=harness.fence)
    except SessionConflict:
        pass
    else:
        raise AssertionError("a fenced continuation must not write")
