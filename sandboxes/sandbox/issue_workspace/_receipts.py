"""Durable reviewed-action receipts and stale-session flags.

The mixin shares the session store's SQLite transactions so a receipt cannot be
committed without the session row it belongs to. It is separate from
``_store.py`` to keep the session module small and the idempotency rules local.
"""

from __future__ import annotations

import sqlite3
import uuid

from ._models import (
    ActionName,
    ActionReceipt,
    ActionState,
    ReceiptNotFound,
    SessionNotFound,
    VerificationSession,
    now_iso,
)


class ActionReceiptMixin:
    """Receipt table plus the stale flag on an Issue Verification Session."""

    def _ensure_action_tables(self, c) -> None:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS issue_verification_action_receipts(
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                action TEXT NOT NULL,
                reviewed_version TEXT NOT NULL,
                state TEXT NOT NULL,
                data TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(session_id, action, reviewed_version)
            );
            CREATE INDEX IF NOT EXISTS issue_verification_action_receipts_session
                ON issue_verification_action_receipts(session_id);
            """
        )

    @staticmethod
    def _receipt(row) -> ActionReceipt | None:
        return ActionReceipt.model_validate_json(row[0]) if row else None

    def receipt(
        self, session_id: str, action: ActionName, reviewed_version: str
    ) -> ActionReceipt | None:
        with self._lock, sqlite3.connect(self.db_path, timeout=10) as c:
            row = c.execute(
                "SELECT data FROM issue_verification_action_receipts "
                "WHERE session_id=? AND action=? AND reviewed_version=?",
                (session_id, action, reviewed_version),
            ).fetchone()
        return ActionReceipt.model_validate_json(row[0]) if row else None

    def receipts(self, session_id: str) -> list[ActionReceipt]:
        with self._lock, sqlite3.connect(self.db_path, timeout=10) as c:
            rows = c.execute(
                "SELECT data FROM issue_verification_action_receipts "
                "WHERE session_id=? ORDER BY rowid",
                (session_id,),
            ).fetchall()
        return [ActionReceipt.model_validate_json(row[0]) for row in rows]

    def begin_receipt(
        self,
        session_id: str,
        action: ActionName,
        reviewed_version: str,
        payload: dict[str, str],
        marker: str | None,
    ) -> tuple[ActionReceipt, bool]:
        """Return the one receipt for this action/version, inserting intent once."""
        with self._tx() as c:
            row = c.execute(
                "SELECT data FROM issue_verification_action_receipts "
                "WHERE session_id=? AND action=? AND reviewed_version=?",
                (session_id, action, reviewed_version),
            ).fetchone()
            existing = self._receipt(row)
            if existing is not None:
                return existing, False
            receipt = ActionReceipt(
                id=uuid.uuid4().hex,
                session_id=session_id,
                action=action,
                reviewed_version=reviewed_version,
                state="intent",
                payload=payload,
                marker=marker,
            )
            c.execute(
                "INSERT INTO issue_verification_action_receipts "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    receipt.id,
                    receipt.session_id,
                    receipt.action,
                    receipt.reviewed_version,
                    receipt.state,
                    receipt.model_dump_json(),
                    receipt.created_at,
                    receipt.updated_at,
                ),
            )
            return receipt, True

    def set_receipt_state(
        self,
        receipt_id: str,
        state: ActionState,
        *,
        detail: str | None = None,
    ) -> ActionReceipt:
        with self._tx() as c:
            row = c.execute(
                "SELECT data FROM issue_verification_action_receipts WHERE id=?",
                (receipt_id,),
            ).fetchone()
            if not row:
                raise ReceiptNotFound("Issue action receipt was not found")
            current = ActionReceipt.model_validate_json(row[0])
            updated = current.model_copy(
                update={"state": state, "detail": detail, "updated_at": now_iso()}
            )
            c.execute(
                "UPDATE issue_verification_action_receipts SET state=?,updated_at=?,data=? "
                "WHERE id=?",
                (
                    updated.state,
                    updated.updated_at,
                    updated.model_dump_json(),
                    updated.id,
                ),
            )
            return updated

    def mark_stale(self, session_id: str, reason: str) -> VerificationSession:
        """Mark the reviewed session stale without losing findings or rounds."""
        with self._tx() as c:
            row = c.execute(
                "SELECT data FROM issue_verification_sessions WHERE id=?",
                (session_id,),
            ).fetchone()
            if not row:
                raise SessionNotFound("Issue Verification Session was not found")
            session = VerificationSession.model_validate_json(row[0])
            updated = session.model_copy(
                update={
                    "stale": True,
                    "stale_reason": reason,
                    "action_receipts": [],
                    "updated_at": now_iso(),
                }
            )
            c.execute(
                "UPDATE issue_verification_sessions SET updated_at=?,data=? WHERE id=?",
                (updated.updated_at, updated.model_dump_json(), updated.id),
            )
            return updated
