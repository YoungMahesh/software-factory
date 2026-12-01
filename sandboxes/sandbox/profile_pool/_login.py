"""Login Attempt holds: the 15-minute lease on one Profile while an operator signs in.

The pool owns the hold: starting it, expiring it, cancelling it, and fenced publication of the saved login.
A provider's LoginHold subclass owns only its sign-in payload steps (device code, OAuth code flow).
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from typing import Any
from uuid import uuid4

from ._core import PoolCore, Slot
from ._models import LOGIN_PREFIX, PENDING, AttemptIndex, Scope

LOGIN_LEASE = timedelta(minutes=15)


class LoginHold:
    """One Login Attempt on one Profile. Subclasses add provider steps and the hooks below."""

    dispatches = False  # does starting an attempt hand work to a background worker?
    expires = PENDING  # statuses an expired lease turns into "expired"

    def __init__(self, pool: "LoginVerbs", scope: dict | Scope, label: str, attempt_id: str):
        self.pool, self.scope, self.label, self.attempt_id = pool, scope, label, attempt_id

    # -- provider hooks ----------------------------------------------------------------------------------
    @classmethod
    def new_attempt(cls, row: Any, **base: Any) -> Any:
        raise NotImplementedError

    @classmethod
    def scrub(cls, row: Any) -> None:
        """Forgets sign-in payload (URLs, codes, PKCE secrets) once it is no longer needed."""

    @classmethod
    def expire(cls, row: Any, current) -> None:
        if row.attempt and row.attempt.status in cls.expires:
            cls._close(row, "expired", None, current)
        cls.scrub(row)

    @classmethod
    def succeeded(cls, row: Any, current) -> None:
        if row.attempt:
            cls._close(row, "succeeded", None, current)

    @classmethod
    def _close(cls, row: Any, status: str, error: str | None, current) -> None:
        row.attempt.status, row.attempt.error, row.attempt.finished_at = status, error, current
        cls.scrub(row)

    # -- guarded access ----------------------------------------------------------------------------------
    @property
    def _title(self) -> str:
        return self.pool.adapter.title

    def _stale(self) -> ValueError:
        return ValueError(f"{self._title} login attempt is no longer current")

    @contextmanager
    def _attempt(self):
        """The attempt's record under the store lock, needing no Modal access. Yields (key, row)."""
        pool, store = self.pool, self.pool.store
        with store._lock:
            target = Scope.model_validate(self.scope)
            attempt_id = store._validate_id(self.attempt_id)
            with store._tx(read_only=True) as conn:
                index = store._db_get_profile_attempt(conn, attempt_id, pool.adapter.name)
            effective = Scope(profile=target.profile or pool.backend.active_profile())
            # Attempts indexed before testing volumes were removed carry testing=False; a testing=True one is stale.
            stored = {key: value for key, value in index.scope.items() if (key, value) != ("testing", False)} if index else None
            if not index or stored != effective.model_dump() or (self.label and index.label != self.label):
                raise self._stale()
            key = store._validate_id(index.record_key)
            row = pool._record(key)
            if not row.attempt or row.attempt.id != attempt_id:
                raise self._stale()
            pool._expire(key, row)
            yield key, row

    @contextmanager
    def _slot(self):
        """The attempt's Profile after inspecting every volume, for steps that touch credentials. Yields (slot, snapshot)."""
        pool = self.pool
        with pool.store._lock:
            snapshot = pool._snapshot(Scope.model_validate(self.scope))
            yield pool._slot(snapshot, self.label), snapshot

    def _live(self, row: Any) -> bool:
        return bool(row.attempt and row.attempt.status in PENDING and row.lease == LOGIN_PREFIX + row.attempt.id)

    def _current_slot(self, slot: Slot) -> None:
        if not slot.row.attempt or slot.row.attempt.id != self.attempt_id:
            raise self._stale()

    def _close_and_release(self, key: str, row: Any, status: str, error: str | None = None) -> None:
        self._close(row, status, error, self.pool.backend.now())
        row.lease = row.lease_until = None
        self.pool._save(key, row)

    # -- shared transitions ------------------------------------------------------------------------------
    def poll(self) -> dict:
        with self._attempt() as (_, row):
            return row.attempt.model_dump(mode="json")

    def cancel(self) -> dict:
        with self._attempt() as (key, row):
            if row.attempt.status in PENDING:
                self._close_and_release(key, row, "cancelled")
            return row.attempt.model_dump(mode="json")

    def _publish(self, slot: Slot, files: dict[str, bytes], account: str | None, *, saving: bool) -> bool:
        """Durable intent, then the upload. True when saved; False leaves the Profile reserved as `unknown`."""
        pool, row = self.pool, slot.row
        pool._record_intent(slot, "login", files, account)
        if saving:
            self._close(row, "saving", None, pool.backend.now())
        else:
            self.scrub(row)
        pool._save(slot.key, row)  # Durable intent fences recovery after an ambiguous upload.
        try:
            pool._upload(slot.profile.volume, files)
        except Exception:
            self._close(row, "unknown", "Credential save could not be confirmed; this profile remains reserved.", pool.backend.now())
            pool._save(slot.key, row)
            return False
        current = pool.backend.now()
        row.account, row.last_login_at = row.publication_account, current
        row.publication_kind = row.publication_digest = row.publication_account = row.lease = row.lease_until = None
        self._close(row, "succeeded", None, current)
        pool._save(slot.key, row)
        return True


class LoginVerbs(PoolCore):
    def begin_login(self, scope: dict | Scope, label: str) -> dict:
        """Starts, or resumes, the Login Attempt on a free Profile. {attempt, dispatch}: dispatch asks the
        caller to hand the attempt to its background worker (once)."""
        target, flow = Scope.model_validate(scope), self.adapter.flow
        with self.store._lock:
            snapshot = self._snapshot(target)
            slot = self._slot(snapshot, label)
            row = slot.row
            if row.attempt and row.attempt.status in PENDING:
                return {"attempt": row.attempt.model_dump(mode="json"), "dispatch": False}
            if not self._free(slot):
                owner = slot.profile.sandbox_name or (
                    f"{self.adapter.title} login" if row.lease and row.lease.startswith(LOGIN_PREFIX)
                    else "Quota Refresher" if row.lease else slot.profile.state)
                raise ValueError(f"{self.adapter.title} {label} is unavailable: {owner}")
            current = self.backend.now()
            row.attempt = flow.new_attempt(row, id=uuid4().hex, started_at=current, expires_at=current + LOGIN_LEASE)
            row.lease, row.lease_until = LOGIN_PREFIX + row.attempt.id, row.attempt.expires_at
            index = AttemptIndex(record_key=slot.key, scope=Scope(profile=snapshot.modal_profile).model_dump(), label=label)
            self._save(slot.key, row, index)
            return {"attempt": row.attempt.model_dump(mode="json"), "dispatch": flow.dispatches}

    def login(self, scope: dict | Scope, label: str, attempt_id: str) -> LoginHold:
        """A handle on one Login Attempt hold; its steps are the provider's."""
        return self.adapter.flow(self, scope, label, attempt_id)
