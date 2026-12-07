"""Durable verification Q&A rounds through the real routes and store."""

from __future__ import annotations

from issue_rounds_support import (
    NOW,
    QUESTIONS,
    answer,
    awaiting,
    client_for,
    findings_for,
    handler_for,
    service_for,
    start,
)
from sandbox.issue_workspace import (
    IssueVersion,
    VerificationRound,
    VerificationSession,
)
from sandbox.issue_workspace._store import IssueWorkspaceStore


def test_yes_accepts_the_exact_recommendation_and_custom_stores_operator_text(
    tmp_path,
):
    handler, calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session, _round = awaiting(client, store, QUESTIONS)

    response = answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {
                "question_id": "r1-2",
                "mode": "custom",
                "custom_answer": "No, remove it now instead.",
            },
        ],
    )

    assert response.status_code == 200
    answered = response.json()
    assert answered["state"] == "queued"
    assert answered["continue_pending"] is True
    assert answered["pending_round"] == 1
    assert answered["deadline_at"] is None
    assert answered["remaining_seconds"] == 600
    round_one = answered["rounds"][0]
    assert round_one["state"] == "submitted"
    assert round_one["submitted_at"]
    assert round_one["questions"][0]["state"] == "answered"
    assert round_one["questions"][0]["answer"] == {
        "mode": "yes",
        "text": "Yes, remove it in the update",
    }
    assert round_one["questions"][1]["answer"] == {
        "mode": "custom",
        "text": "No, remove it now instead.",
    }
    assert answered["questions"][0]["answer"]["text"] == (
        "Yes, remove it in the update"
    )
    assert sorted(path for method, path in calls if method == "GET") == [
        "/repos/acme/widgets/issues/9",
        "/repos/acme/widgets/issues/9/dependencies/blocked_by",
        "/repos/acme/widgets/issues/9/dependencies/blocking",
    ]
    assert {method for method, _path in calls} == {"GET"}


def test_incomplete_unknown_stale_and_repeated_submissions_never_advance_twice(
    tmp_path,
):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session, _round = awaiting(client, store, QUESTIONS)

    missing = answer(
        client,
        session["id"],
        1,
        [{"question_id": "r1-1", "mode": "yes"}],
    )
    unknown = answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "yes"},
            {"question_id": "r9-9", "mode": "yes"},
        ],
    )
    duplicate = answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-1", "mode": "custom", "custom_answer": "again"},
            {"question_id": "r1-2", "mode": "yes"},
        ],
    )
    blank_custom = answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "custom", "custom_answer": "   "},
        ],
    )
    stale = answer(
        client,
        session["id"],
        2,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "yes"},
        ],
    )

    assert [missing.status_code, unknown.status_code, duplicate.status_code] == [
        409,
        409,
        409,
    ]
    assert blank_custom.status_code == 409
    assert stale.status_code == 409
    assert store.require(session["id"]).state == "awaiting_answers"
    assert store.require(session["id"]).rounds[0].state == "awaiting"

    accepted = answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "custom", "custom_answer": "Keep it"},
        ],
    )
    repeated = answer(
        client,
        session["id"],
        1,
        [
            {"question_id": "r1-1", "mode": "yes"},
            {"question_id": "r1-2", "mode": "custom", "custom_answer": "Keep it"},
        ],
    )
    not_awaiting = answer(client, session["id"], 1, [])

    assert accepted.status_code == 200
    assert repeated.status_code == 409
    assert "already" in repeated.json()["detail"].lower()
    assert not_awaiting.status_code == 409
    persisted = store.require(session["id"])
    assert persisted.rounds[0].state == "submitted"
    assert persisted.continue_pending is True


def test_multiple_rounds_keep_prior_answers_findings_and_evidence_in_order(tmp_path):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session, _round = awaiting(client, store, QUESTIONS[0:1])
    answer(
        client,
        session["id"],
        1,
        [{"question_id": "r1-1", "mode": "yes"}],
    )

    second = findings_for(2, [("What about the shim?", "Keep it for one release")])
    first_round = store.require(session["id"]).rounds[0]
    round_two = VerificationRound(
        index=2,
        state="awaiting",
        questions=second.questions,
        findings=second.model_copy(update={"questions": []}),
        created_at="2026-12-07T12:03:00Z",
    )
    store.update_session(
        session["id"],
        state="awaiting_answers",
        findings=second,
        rounds=[first_round, round_two],
        remaining_seconds=450,
        deadline_at=None,
    )
    submitted = answer(
        client,
        session["id"],
        2,
        [{"question_id": "r2-1", "mode": "custom", "custom_answer": "Drop it now"}],
    )

    assert submitted.status_code == 200
    rounds = submitted.json()["rounds"]
    assert [row["index"] for row in rounds] == [1, 2]
    assert [row["state"] for row in rounds] == ["submitted", "submitted"]
    assert rounds[0]["questions"][0]["answer"]["text"] == "Yes, remove it in the update"
    assert rounds[0]["findings"]["summary"] == "Findings for round 1"
    assert rounds[1]["questions"][0]["answer"]["text"] == "Drop it now"
    assert rounds[1]["findings"]["evidence"][0]["file"] == "src/round2.py"
    assert submitted.json()["findings"]["summary"] == "Findings for round 2"


def test_legacy_flat_questions_serialize_as_round_one(tmp_path):
    handler, _calls = handler_for()
    service, store = service_for(tmp_path, handler)
    client = client_for(service)
    session = start(client).json()
    legacy_findings = findings_for(1, QUESTIONS[0:1])
    legacy = VerificationSession(
        id=session["id"],
        repo="acme/widgets",
        number=9,
        state="awaiting_answers",
        issue_version=IssueVersion(**session["issue_version"]),
        model=session["model"],
        findings=legacy_findings,
        questions=legacy_findings.questions,
    )
    store.update_session(
        session["id"],
        **legacy.model_dump(exclude={"id", "repo", "number"}),
    )

    stored = IssueWorkspaceStore(
        tmp_path / "factory.db", clock=lambda: NOW.timestamp()
    ).require(session["id"])

    assert len(stored.rounds) == 1
    assert stored.rounds[0].index == 1
    assert stored.rounds[0].state == "awaiting"
    assert stored.rounds[0].questions[0].id == "r1-1"
    assert stored.questions == stored.rounds[0].questions
