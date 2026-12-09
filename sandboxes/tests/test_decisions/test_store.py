"""Unit tests for durable operator decisions in the `decisions` table (ADR 0158 amendment)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sandbox.decisions import (
    DECISION_SCHEMA_VERSION,
    DecisionConflictError,
    DecisionEvidence,
    DecisionIntegrityError,
    DecisionLeakCheck,
    DecisionNotFoundError,
    DecisionStateError,
    DecisionStore,
    DecisionValidationError,
    PendingDecision,
    assert_no_secrets,
    compute_text_sha256,
    parse_decision,
    serialize_decision,
    validate_decision_id,
)


def test_secret_exclusion_rejects_secret_keys_patterns_and_known_secrets() -> None:
    with pytest.raises(DecisionValidationError, match="cannot hold credential values"):
        assert_no_secrets({"api_key": "harmless-label"})
    with pytest.raises(
        DecisionValidationError, match="cannot contain a credential or secret value"
    ):
        assert_no_secrets(
            {"exact_text": "AGE-SECRET-KEY-1234567890ABCDEFGHIJKLMNOPQRST"}
        )
    with pytest.raises(
        DecisionValidationError, match="cannot contain a credential or secret value"
    ):
        assert_no_secrets(
            {"exact_text": "postgres://user:supersecret@db.internal:5432/app"}
        )
    with pytest.raises(
        DecisionValidationError, match="cannot contain a credential or secret value"
    ):
        assert_no_secrets(
            {"exact_text": "token=runtime-top-secret"},
            known_secrets=("runtime-top-secret",),
        )


def test_create_reuse_pending_and_approve_with_sha256_check(tmp_path) -> None:
    store = DecisionStore(tmp_path / "factory.db")
    text = "Adopt features for example-service:\n- database"

    created = store.create(
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt database",
        exact_text=text,
        evidence=[DecisionEvidence(label="Scan", detail="pg in src/db.ts")],
        details={"features": ["web", "database"], "signup_emails": []},
    )
    assert created.state == "pending"
    assert created.sha256 == compute_text_sha256(text)
    assert created.text_matches_sha256

    reused = store.create(
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt database",
        exact_text=text,
        details={"features": ["web", "database"]},
    )
    assert reused.id == created.id

    with pytest.raises(DecisionIntegrityError, match="sha256"):
        store.answer(created.id, decision="approved", expected_sha256="f" * 64)

    approved = store.answer(
        created.id,
        decision="approved",
        expected_sha256=created.sha256,
        answered_by="operator",
        answer_payload={"features": ["web", "database"]},
        note="Looks right",
    )
    assert approved.state == "approved"
    assert approved.answered_by == "operator"
    assert approved.answer == {
        "features": ["web", "database"],
        "decision": "approved",
        "note": "Looks right",
    }

    with pytest.raises(DecisionStateError, match="already approved"):
        store.answer(created.id, decision="declined", expected_sha256=created.sha256)

    found = store.require_approved(
        created.id,
        expected_kind="project-feature-adoption",
        expected_repo="example-service",
        expected_text=text,
        expected_sha256=created.sha256,
    )
    assert found.id == created.id


def test_tampered_text_detected_on_read_and_refused_on_answer_and_require(
    tmp_path,
) -> None:
    store = DecisionStore(tmp_path / "factory.db")
    created = store.create(
        kind="host-key-pin",
        subject="factory.example",
        title="Pin SSH host key",
        exact_text="Pin ed25519 fingerprint SHA256:abc",
    )
    with store.database.transaction() as conn:
        conn.execute(
            "UPDATE decisions SET exact_text=? WHERE id=?",
            ("Pin DIFFERENT fingerprint!", created.id),
        )

    parsed = store.read(created.id)
    assert parsed is not None
    assert not parsed.text_matches_sha256
    assert parsed.sha256 == compute_text_sha256("Pin ed25519 fingerprint SHA256:abc")

    with pytest.raises(
        DecisionIntegrityError, match="no longer matches|does not match"
    ):
        store.answer(created.id, decision="approved")
    with pytest.raises(DecisionIntegrityError, match="no longer matches|invalid"):
        store.require_approved(created.id)


def test_absorption_proposal_blocks_approval_without_passing_leak_check(
    tmp_path,
) -> None:
    store = DecisionStore(tmp_path / "factory.db")
    blocked = store.create(
        kind="absorption-proposal",
        subject="example-service/prop-1",
        repo="example-service",
        title="File absorption proposal",
        exact_text="Propose pattern X",
        leak_check=DecisionLeakCheck(passed=False, refusals=("Secret token literal",)),
    )
    with pytest.raises(DecisionStateError, match="leak check"):
        store.answer(blocked.id, decision="approved", expected_sha256=blocked.sha256)

    declined = store.answer(
        blocked.id, decision="declined", expected_sha256=blocked.sha256
    )
    assert declined.state == "declined"


def test_list_orders_pending_first_and_missing_or_invalid_ids_are_refused(
    tmp_path,
) -> None:
    store = DecisionStore(tmp_path / "factory.db")
    d1 = store.create(
        kind="deploy-approval", subject="web", title="Deploy v1", exact_text="Deploy v1"
    )
    d2 = store.create(
        kind="deploy-approval", subject="api", title="Deploy v2", exact_text="Deploy v2"
    )
    store.answer(d1.id, decision="approved", expected_sha256=d1.sha256)

    listed = store.list_all()
    assert [item.id for item in listed] == [d2.id, d1.id]

    with pytest.raises(DecisionStateError, match="already approved"):
        store.answer(d1.id, decision="approved", expected_sha256=d1.sha256)
    with pytest.raises(DecisionNotFoundError):
        store.require_approved("missing-decision")
    with pytest.raises(DecisionValidationError):
        validate_decision_id("../bad")
    assert DECISION_SCHEMA_VERSION == 1


def test_import_is_idempotent_and_refuses_a_different_record_with_the_same_id(
    tmp_path,
) -> None:
    store = DecisionStore(tmp_path / "factory.db")
    record = PendingDecision(
        id="adoption-example-service-1a2b3c4d",
        kind="project-feature-adoption",
        subject="example-service",
        repo="example-service",
        title="Adopt database",
        exact_text="Adopt database for example-service",
        sha256=compute_text_sha256("Adopt database for example-service"),
        who_may_answer="operator",
        state="approved",
        created_at="2026-12-01T00:00:00+00:00",
        answered_at="2026-12-01T00:05:00+00:00",
        answered_by="operator",
        answer={"decision": "approved", "features": ["database"]},
    )

    assert store.import_record(record) is True
    assert store.import_record(record) is False
    assert store.read(record.id) == record

    with pytest.raises(DecisionConflictError, match="different content"):
        store.import_record(replace(record, title="Changed title"))


def test_legacy_yaml_parse_and_serialize_still_round_trip() -> None:
    record = PendingDecision(
        id="deploy-approval-web-1a2b3c4d",
        kind="deploy-approval",
        subject="web",
        title="Deploy v1",
        exact_text="Deploy v1",
        sha256=compute_text_sha256("Deploy v1"),
        who_may_answer="operator",
        state="pending",
        created_at="2026-12-01T00:00:00+00:00",
    )
    parsed = parse_decision(serialize_decision(record))
    assert parsed == record
