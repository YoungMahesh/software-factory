"""Durable Issue Verification Session state in the Factory Host SQLite database."""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sandbox.automations._store import AutomationStore

from ._models import (
    SessionConflict,
    SessionNotFound,
    VerificationSession,
    now_iso,
)

ACTIVE_STATES = (
    "queued",
    "preparing",
    "verifying",
    "awaiting_answers",
    "ready",
    "needs_decision",
    "quota_blocked",
)
POLLING_STATES = ("queued", "preparing", "verifying")


class IssueWorkspaceStore:
    """Sessions share ``factory.db`` with automations and its host lease row."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        automations: AutomationStore | None = None,
        clock=None,
        deadline_minutes: int = 90,
    ):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.automations = automations or AutomationStore(self.db_path)
        self.clock = clock or time.time
        self.deadline_minutes = deadline_minutes
        self._lock = threading.RLock()
        with self._tx() as c:
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS issue_verification_sessions(
                    id TEXT PRIMARY KEY,
                    repo TEXT NOT NULL,
                    number INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS issue_verification_sessions_issue
                    ON issue_verification_sessions(repo, number, state);
                CREATE INDEX IF NOT EXISTS issue_verification_sessions_state
                    ON issue_verification_sessions(state);
                """
            )

    @contextmanager
    def _tx(self):
        with self._lock:
            c = sqlite3.connect(self.db_path, timeout=15, isolation_level=None)
            c.row_factory = sqlite3.Row
            try:
                c.execute("BEGIN IMMEDIATE")
                yield c
                c.commit()
            except Exception:
                c.rollback()
                raise
            finally:
                c.close()

    @staticmethod
    def _session(row) -> VerificationSession | None:
        return VerificationSession.model_validate_json(row[0]) if row else None

    def create_or_active(
        self, session: VerificationSession
    ) -> tuple[VerificationSession, bool]:
        """Return the one active session for the Issue, or insert this queued session."""
        with self._tx() as c:
            placeholders = ",".join("?" for _ in ACTIVE_STATES)
            row = c.execute(
                f"SELECT data FROM issue_verification_sessions WHERE repo=? AND number=? "
                f"AND state IN ({placeholders}) ORDER BY rowid DESC LIMIT 1",
                (session.repo.casefold(), session.number, *ACTIVE_STATES),
            ).fetchone()
            if row:
                return VerificationSession.model_validate_json(row[0]), False
            c.execute(
                "INSERT INTO issue_verification_sessions VALUES(?,?,?,?,?,?,?)",
                (
                    session.id,
                    session.repo.casefold(),
                    session.number,
                    session.state,
                    session.created_at,
                    session.updated_at,
                    session.model_dump_json(),
                ),
            )
            return session, True

    def active(self, repo: str, number: int) -> VerificationSession | None:
        placeholders = ",".join("?" for _ in ACTIVE_STATES)
        with self._lock, sqlite3.connect(self.db_path, timeout=10) as c:
            row = c.execute(
                f"SELECT data FROM issue_verification_sessions WHERE repo=? AND number=? "
                f"AND state IN ({placeholders}) ORDER BY rowid DESC LIMIT 1",
                (repo.casefold(), number, *ACTIVE_STATES),
            ).fetchone()
        return VerificationSession.model_validate_json(row[0]) if row else None

    def get(self, session_id: str) -> VerificationSession | None:
        with self._lock, sqlite3.connect(self.db_path, timeout=10) as c:
            row = c.execute(
                "SELECT data FROM issue_verification_sessions WHERE id=?", (session_id,)
            ).fetchone()
        return VerificationSession.model_validate_json(row[0]) if row else None

    def require(self, session_id: str) -> VerificationSession:
        session = self.get(session_id)
        if session is None:
            raise SessionNotFound("Issue Verification Session was not found")
        return session

    def claim_queued(self, owner: str, now: datetime, ttl_seconds: int = 60):
        """Atomically take the host lease and enter preparing for one queued session."""
        if now.tzinfo is None:
            raise ValueError("Session claim time must be timezone aware")
        now_epoch = now.timestamp()
        with self._tx() as c:
            rows = c.execute(
                "SELECT data FROM issue_verification_sessions WHERE state='queued' "
                "ORDER BY rowid LIMIT 50"
            ).fetchall()
            for row in rows:
                session = VerificationSession.model_validate_json(row[0])
                lease = c.execute(
                    "SELECT run_id,owner,fence,until_at FROM automation_lease WHERE id=1"
                ).fetchone()
                held_until = float(lease[3] or 0) if lease else 0
                if (
                    lease
                    and lease[0]
                    and held_until > now_epoch
                    and lease[0] != session.id
                ):
                    return None
                fence = (lease[2] if lease else 0) + 1
                c.execute(
                    "UPDATE automation_lease SET run_id=?,owner=?,fence=?,until_at=? WHERE id=1",
                    (session.id, owner, fence, str(now_epoch + ttl_seconds)),
                )
                claimed = session.model_copy(
                    update={
                        "state": "preparing",
                        "claimed_at": now.isoformat(),
                        "deadline_at": (
                            now + timedelta(minutes=self.deadline_minutes)
                        ).isoformat(),
                        "error": None,
                        "failure_stage": None,
                        "updated_at": now_iso(),
                    }
                )
                changed = c.execute(
                    "UPDATE issue_verification_sessions SET state=?,updated_at=?,data=? "
                    "WHERE id=? AND state='queued'",
                    (
                        claimed.state,
                        claimed.updated_at,
                        claimed.model_dump_json(),
                        claimed.id,
                    ),
                )
                if changed.rowcount:
                    return claimed, fence
                c.execute(
                    "UPDATE automation_lease SET run_id=NULL,owner=NULL,until_at=NULL "
                    "WHERE id=1 AND run_id=? AND fence=?",
                    (session.id, fence),
                )
        return None

    def update_session(
        self, session_id: str, *, fence: int | None = None, **updates
    ) -> VerificationSession:
        with self._tx() as c:
            row = c.execute(
                "SELECT data FROM issue_verification_sessions WHERE id=?", (session_id,)
            ).fetchone()
            if not row:
                raise SessionNotFound("Issue Verification Session was not found")
            if fence is not None:
                self._assert_fence(c, session_id, fence)
            current = VerificationSession.model_validate_json(row[0])
            updates.setdefault("updated_at", now_iso())
            updated = VerificationSession.model_validate(
                {**current.model_dump(), **updates}
            )
            c.execute(
                "UPDATE issue_verification_sessions SET state=?,updated_at=?,data=? WHERE id=?",
                (
                    updated.state,
                    updated.updated_at,
                    updated.model_dump_json(),
                    session_id,
                ),
            )
            return updated

    def assert_fence(self, session_id: str, fence: int) -> None:
        with self._lock, sqlite3.connect(self.db_path, timeout=10) as c:
            self._assert_fence(c, session_id, fence)

    def _assert_fence(self, c, session_id: str, fence: int) -> None:
        lease = c.execute(
            "SELECT run_id,fence,until_at FROM automation_lease WHERE id=1"
        ).fetchone()
        if (
            not lease
            or lease[0] != session_id
            or lease[1] != fence
            or not lease[2]
            or float(lease[2]) <= self.clock()
        ):
            raise SessionConflict("Verification worker lease was fenced or expired")

    def release(self, session_id: str, fence: int) -> bool:
        return self.automations.release_host_lease(session_id, fence)

    def recover_incomplete(self) -> int:
        """Requeue sessions left preparing/verifying by a stopped host worker."""
        with self._tx() as c:
            rows = c.execute(
                "SELECT data FROM issue_verification_sessions "
                "WHERE state IN ('preparing','verifying')"
            ).fetchall()
            for row in rows:
                session = VerificationSession.model_validate_json(row[0])
                recovered = session.model_copy(
                    update={
                        "state": "queued",
                        "claimed_at": None,
                        "deadline_at": None,
                        "error": None,
                        "failure_stage": None,
                        "updated_at": now_iso(),
                    }
                )
                c.execute(
                    "UPDATE issue_verification_sessions SET state='queued',updated_at=?,data=? "
                    "WHERE id=? AND state IN ('preparing','verifying')",
                    (recovered.updated_at, recovered.model_dump_json(), recovered.id),
                )
            return len(rows)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
