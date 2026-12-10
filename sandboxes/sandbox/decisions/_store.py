"""SQLite persistence for durable operator decisions (`decisions` in `factory.db`, ADR 0158 amendment)."""

from __future__ import annotations

import hmac
import re
import sqlite3
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from sandbox.factory_db import FactoryDatabase

from ._models import (
    DECISION_KINDS,
    DecisionConflictError,
    DecisionEvidence,
    DecisionIntegrityError,
    DecisionLeakCheck,
    DecisionNotFoundError,
    DecisionStateError,
    DecisionValidationError,
    PendingDecision,
    compute_text_sha256,
    utc_now_iso,
    validate_decision_id,
)
from ._rows import (
    COLUMNS,
    SCHEMA,
    assert_record_secrets,
    evidence_json,
    json_text,
    leak_json,
    row_to_record,
    validate_import,
)

_SLUG = re.compile(r"[^a-z0-9]+")


def _slug_prefix(kind: str, subject: str) -> str:
    raw = _SLUG.sub("-", f"{kind.split('-', 1)[0]}-{subject}".lower()).strip("-")
    return raw[:40].strip("-") or "decision"


def require_approved_record(
    record: PendingDecision | None,
    *,
    expected_kind: str | None = None,
    expected_repo: str | None = None,
    expected_text: str | None = None,
    expected_sha256: str | None = None,
) -> PendingDecision:
    """The one approval rule shared by the backend and the CLI (ADR 0158 decision 3)."""
    if record is None:
        raise DecisionNotFoundError("Decision was not found.")
    if expected_kind is not None and record.kind != expected_kind:
        raise DecisionValidationError(
            f"Decision '{record.id}' is kind '{record.kind}', expected '{expected_kind}'."
        )
    if expected_repo is not None and record.repo != expected_repo:
        raise DecisionValidationError(
            f"Decision '{record.id}' belongs to '{record.repo}', not '{expected_repo}'."
        )
    if not record.text_matches_sha256:
        raise DecisionIntegrityError(
            f"Decision '{record.id}' approval is invalid: exact text no longer matches its sha256."
        )
    if expected_sha256 is not None and not hmac.compare_digest(
        expected_sha256.strip().lower(), record.sha256.lower()
    ):
        raise DecisionIntegrityError(
            f"Decision '{record.id}' sha256 does not match the confirmed digest."
        )
    if expected_text is not None:
        actual_sha = compute_text_sha256(expected_text)
        if (
            not hmac.compare_digest(actual_sha, record.sha256.lower())
            or expected_text != record.exact_text
        ):
            raise DecisionIntegrityError(
                f"Decision '{record.id}' text changed after approval (sha256 mismatch)."
            )
    if record.state != "approved":
        raise DecisionStateError(
            f"Decision '{record.id}' is {record.state}; operator approval is required first."
        )
    return record


class DecisionStore:
    """Reads, creates, imports, and appends answers to the `decisions` table."""

    def __init__(self, database: FactoryDatabase | Path | str):
        self.database = FactoryDatabase.coerce(database)
        self.database.register_schema("decisions", SCHEMA)

    def read(self, decision_id: str) -> PendingDecision | None:
        clean_id = validate_decision_id(decision_id)
        with self.database.read() as conn:
            row = conn.execute(
                f"SELECT {COLUMNS} FROM decisions WHERE id=?", (clean_id,)
            ).fetchone()
        return row_to_record(row) if row is not None else None

    def list_all(
        self,
        *,
        state: str | None = None,
        repo: str | None = None,
        kind: str | None = None,
    ) -> list[PendingDecision]:
        clauses: list[str] = []
        values: list[Any] = []
        if state is not None:
            clauses.append("state = ?")
            values.append(state)
        if repo is not None:
            clauses.append("repo = ?")
            values.append(repo)
        if kind is not None:
            clauses.append("kind = ?")
            values.append(kind)
        query = f"SELECT {COLUMNS} FROM decisions"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        with self.database.read() as conn:
            rows = conn.execute(query, tuple(values)).fetchall()
        decisions = [row_to_record(row) for row in rows]
        pending = sorted(
            (d for d in decisions if d.state == "pending"),
            key=lambda d: (d.created_at, d.id),
            reverse=True,
        )
        answered = sorted(
            (d for d in decisions if d.state != "pending"),
            key=lambda d: (d.answered_at or d.created_at, d.id),
            reverse=True,
        )
        return [*pending, *answered]

    def create(
        self,
        *,
        kind: str,
        subject: str,
        title: str,
        exact_text: str,
        repo: str | None = None,
        who_may_answer: str = "operator",
        evidence: tuple[DecisionEvidence, ...] | list[DecisionEvidence] = (),
        leak_check: DecisionLeakCheck | None = None,
        details: dict[str, Any] | None = None,
        decision_id: str | None = None,
        known_secrets: tuple[str, ...] = (),
        reuse_pending: bool = True,
    ) -> PendingDecision:
        if kind not in DECISION_KINDS:
            raise DecisionValidationError(f"Unsupported decision kind {kind!r}.")
        clean_subject = (subject or "").strip()
        clean_title = (title or "").strip()
        clean_who = (who_may_answer or "").strip()
        if (
            not clean_subject
            or not clean_title
            or not exact_text.strip()
            or not clean_who
        ):
            raise DecisionValidationError(
                "Decision requires non-empty subject, title, exact_text, and who_may_answer."
            )
        clean_repo: str | None = None
        if repo is not None:
            from sandbox.projects._manifest import (
                ProjectManifestError,
                validate_repo_name,
            )

            try:
                clean_repo = validate_repo_name(repo)
            except ProjectManifestError as exc:
                raise DecisionValidationError(str(exc)) from None

        sha = compute_text_sha256(exact_text)
        if reuse_pending and decision_id is None:
            with self.database.read() as conn:
                row = conn.execute(
                    f"SELECT {COLUMNS} FROM decisions "
                    "WHERE state='pending' AND kind=? AND subject=? AND sha256=? AND repo IS ? "
                    "ORDER BY created_at LIMIT 1",
                    (kind, clean_subject, sha, clean_repo),
                ).fetchone()
            if row is not None:
                return row_to_record(row)

        clean_id = validate_decision_id(
            decision_id or f"{_slug_prefix(kind, clean_subject)}-{uuid.uuid4().hex[:8]}"
        )
        record = PendingDecision(
            id=clean_id,
            kind=kind,
            subject=clean_subject,
            repo=clean_repo,
            title=clean_title[:200],
            exact_text=exact_text,
            sha256=sha,
            who_may_answer=clean_who,
            state="pending",
            created_at=utc_now_iso(),
            evidence=tuple(evidence),
            leak_check=leak_check,
            details=dict(details or {}),
        )
        assert_record_secrets(record, known_secrets)
        self._insert(record)
        return record

    def import_record(self, record: PendingDecision) -> bool:
        """Import one legacy decision exactly once; return True when it was inserted."""
        validate_import(record)
        with self.database.transaction() as conn:
            row = conn.execute(
                f"SELECT {COLUMNS} FROM decisions WHERE id=?", (record.id,)
            ).fetchone()
            if row is not None:
                existing = row_to_record(row)
                if existing == record:
                    return False
                raise DecisionConflictError(
                    f"Decision '{record.id}' already exists with different content; "
                    "refusing to overwrite it."
                )
            self._insert(record, conn=conn)
            return True

    def _insert(
        self, record: PendingDecision, *, conn: sqlite3.Connection | None = None
    ) -> None:
        values = (
            record.id,
            record.kind,
            record.subject,
            record.repo,
            record.title,
            record.exact_text,
            record.sha256,
            record.who_may_answer,
            record.state,
            record.created_at,
            record.answered_at,
            record.answered_by,
            json_text(record.answer) if record.answer is not None else None,
            evidence_json(record.evidence),
            leak_json(record.leak_check),
            json_text(record.details),
        )
        placeholders = ",".join("?" * len(values))
        try:
            if conn is not None:
                conn.execute(
                    f"INSERT INTO decisions({COLUMNS}) VALUES({placeholders})", values
                )
                return
            with self.database.transaction() as transaction:
                transaction.execute(
                    f"INSERT INTO decisions({COLUMNS}) VALUES({placeholders})", values
                )
        except sqlite3.IntegrityError as exc:
            raise DecisionConflictError(
                f"Decision '{record.id}' already exists."
            ) from exc

    def answer(
        self,
        decision_id: str,
        *,
        decision: str,
        expected_sha256: str | None = None,
        answered_by: str = "operator",
        answer_payload: dict[str, Any] | None = None,
        note: str | None = None,
        known_secrets: tuple[str, ...] = (),
    ) -> PendingDecision:
        if decision not in ("approved", "declined"):
            raise DecisionValidationError(
                "Decision answer must be 'approved' or 'declined'."
            )
        clean_id = validate_decision_id(decision_id)
        with self.database.transaction() as conn:
            row = conn.execute(
                f"SELECT {COLUMNS} FROM decisions WHERE id=?", (clean_id,)
            ).fetchone()
            if row is None:
                raise DecisionNotFoundError(f"Decision '{clean_id}' was not found.")
            current = row_to_record(row)
            if current.state != "pending":
                raise DecisionStateError(
                    f"Decision '{clean_id}' is already {current.state} and cannot be overwritten."
                )
            if not current.text_matches_sha256:
                raise DecisionIntegrityError(
                    f"Decision '{clean_id}' exact text does not match its recorded sha256."
                )
            if expected_sha256 is not None and not hmac.compare_digest(
                expected_sha256.strip().lower(), current.sha256.lower()
            ):
                raise DecisionIntegrityError(
                    f"Decision '{clean_id}' sha256 does not match the reviewed text."
                )
            if (
                current.kind == "absorption-proposal"
                and decision == "approved"
                and (current.leak_check is None or not current.leak_check.passed)
            ):
                raise DecisionStateError(
                    f"Project Absorption proposal '{clean_id}' cannot be approved until the leak check passes."
                )

            merged_answer: dict[str, Any] = dict(answer_payload or {})
            merged_answer["decision"] = decision
            if note and note.strip():
                merged_answer["note"] = note.strip()
            updated = replace(
                current,
                state=decision,
                answered_at=utc_now_iso(),
                answered_by=(answered_by or "operator").strip() or "operator",
                answer=merged_answer,
            )
            assert_record_secrets(updated, known_secrets)
            cursor = conn.execute(
                "UPDATE decisions SET state=?, answered_at=?, answered_by=?, answer_json=? "
                "WHERE id=? AND state='pending'",
                (
                    updated.state,
                    updated.answered_at,
                    updated.answered_by,
                    json_text(updated.answer),
                    clean_id,
                ),
            )
            if cursor.rowcount != 1:
                raise DecisionConflictError(
                    f"Decision '{clean_id}' was already answered by someone else."
                )
            return updated

    def require_approved(
        self,
        decision_id: str,
        *,
        expected_kind: str | None = None,
        expected_repo: str | None = None,
        expected_text: str | None = None,
        expected_sha256: str | None = None,
    ) -> PendingDecision:
        return require_approved_record(
            self.read(decision_id),
            expected_kind=expected_kind,
            expected_repo=expected_repo,
            expected_text=expected_text,
            expected_sha256=expected_sha256,
        )


__all__ = ["DecisionStore", "require_approved_record"]
