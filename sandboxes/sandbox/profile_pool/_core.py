"""Machinery every Profile Pool verb shares: scope, inspection, serialized hold records, reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import os
from typing import Any

from ._adapter import ProviderAdapter
from ._backend import PoolBackend
from ._models import LOGIN_PREFIX, AttemptIndex, PoolView, ProfileView, Scope
from ._volumes import PoolProfile, SandboxClaimFile, inspect_profiles


@dataclass
class Slot:
    profile: PoolProfile
    key: str
    row: Any


@dataclass
class Snapshot:
    modal_profile: str | None
    environment: str
    client: Any
    prefix: str
    testing: bool
    slots: dict[str, Slot]

    def view(self, adapter: ProviderAdapter) -> dict:
        return build_pool_view(adapter, self.modal_profile, self.environment, self.testing, self.prefix,
                               [slot.profile for slot in self.slots.values()],
                               {label: slot.row for label, slot in self.slots.items()})


def build_pool_view(adapter: ProviderAdapter, modal_profile, environment, testing, prefix, profiles, rows) -> dict:
    views = []
    for profile in profiles:
        row = rows.get(profile.label) or adapter.models.Record()
        owner, state = profile.sandbox_name, profile.state
        if row.lease:
            login = row.lease.startswith(LOGIN_PREFIX)
            state, owner = ("login", f"{adapter.title} login") if login else ("quota refresher", "Quota Refresher")
        views.append(ProfileView(**{
            **profile.status(), "state": state, "owner": owner,
            "account": row.account if profile.saved_login else None,
            "last_login_at": row.last_login_at,
            "attempt": row.attempt.model_dump(mode="json") if row.attempt else None,
        }))
    return PoolView(modal_profile=modal_profile, environment=environment, testing=testing,
                    volume_prefix=prefix, profiles=views).model_dump(mode="json")


class PoolCore:
    """One provider's three Profiles in one Modal workspace, with durable hold records in the Factory state store."""

    def __init__(self, store: Any, adapter: ProviderAdapter, backend: PoolBackend):
        self.store, self.adapter, self.backend = store, adapter, backend

    @property
    def configured(self) -> bool:
        return bool(os.environ.get(self.adapter.prefix_env, "").strip())

    def _title_label(self, label: str) -> str:
        return f"{self.adapter.title} {label}"

    # -- scope and inspection -------------------------------------------------------------------------------
    def _resolve(self, scope: Scope):
        modal_profile, environment, client = self.backend.resolve_scope(scope.profile)
        prefix = self.adapter.pool_prefix(os.environ.get(self.adapter.prefix_env, ""), scope.testing)
        if not prefix:
            raise ValueError(f"{self.adapter.prefix_env} is not configured")
        return modal_profile, environment, client, prefix

    def _claim_file(self, profile: PoolProfile, snapshot: Snapshot) -> SandboxClaimFile:
        return SandboxClaimFile(profile.volume, self.backend, self.adapter, snapshot.client, snapshot.environment)

    @staticmethod
    def _key(profile: PoolProfile) -> str:
        # Volume IDs identify the actual workspace/environment, including aliases.
        return hashlib.sha256(profile.volume.object_id.encode()).hexdigest()

    # -- durable hold records -------------------------------------------------------------------------------
    def _record(self, key: str):
        with self.store._tx(read_only=True) as conn:
            return self.store._db_get_profile_record(conn, key, self.adapter.name) or self.adapter.models.Record()

    def _save(self, key: str, row, index: AttemptIndex | None = None) -> None:
        with self.store._tx() as conn:
            if index is not None:
                self.store._db_put_profile_attempt(conn, row.attempt.id, index, self.adapter.name)
            self.store._db_put_profile_record(conn, key, row, self.adapter.name)

    def _expire(self, key: str, row) -> None:
        if row.lease and row.lease_until and self.backend.now() >= row.lease_until:
            self.adapter.flow.expire(row, self.backend.now())
            row.lease = row.lease_until = None
            self._save(key, row)

    def _reconcile(self, slot: Slot) -> None:
        """A write whose response was lost is settled by what the volume now holds, never assumed."""
        row = slot.row
        if not row.publication_digest:
            return
        try:
            digest = self.adapter.digest(row.publication_kind, {
                path: b"".join(slot.profile.volume.read_file(path)) for path in self.adapter.files_for(row.publication_kind)})
        except Exception:
            digest = None
        if digest != row.publication_digest:
            return
        if row.publication_kind == "login":
            row.account, row.last_login_at = row.publication_account, self.backend.now()
            self.adapter.flow.succeeded(row, self.backend.now())
        row.lease = row.lease_until = None
        row.publication_kind = row.publication_digest = row.publication_account = None
        self.adapter.flow.scrub(row)
        self._save(slot.key, row)

    def _snapshot(self, target: Scope, *, expected_prefix: str | None = None) -> Snapshot:
        """Inspects every Profile and settles expired holds. Callers hold the store lock."""
        modal_profile, environment, client, prefix = self._resolve(target)
        if expected_prefix is not None and expected_prefix != prefix:
            raise ValueError(f"{self.adapter.title} profile prefix differs from the Factory Backend configuration")
        slots: dict[str, Slot] = {}
        for profile in inspect_profiles(self.adapter, self.backend, prefix, client, create=True, environment=environment):
            key = self._key(profile)
            row = self._record(key)
            self._expire(key, row)
            slot = Slot(profile, key, row)
            self._reconcile(slot)
            slots[profile.label] = slot
        return Snapshot(modal_profile, environment, client, prefix, target.testing, slots)

    @staticmethod
    def _free(slot: Slot) -> bool:
        return slot.profile.state == "available" and slot.row.lease is None and not slot.row.publication_digest

    def _slot(self, snapshot: Snapshot, label: str) -> Slot:
        if label not in self.adapter.labels:
            raise ValueError(f"Choose {self.adapter.title} Profile A, B, or C")
        return snapshot.slots[label]

    # -- credential publication -----------------------------------------------------------------------------
    def _upload(self, volume: Any, files: dict[str, bytes]) -> None:
        self.adapter.validate(files)
        with volume.batch_upload(force=True) as upload:
            for path, content in files.items():
                upload.put_file(io.BytesIO(content), path, mode=0o600)

    def _record_intent(self, slot: Slot, kind: str, files: dict[str, bytes], account: str | None = None) -> None:
        """Durable intent before any volume write, so an ambiguous upload keeps the Profile reserved."""
        row = slot.row
        row.publication_kind, row.publication_digest = kind, self.adapter.digest(kind, files)
        row.publication_account = account
        row.lease_until = None

    # -- status ---------------------------------------------------------------------------------------------
    def status(self, scope: dict | Scope) -> dict:
        """The Pool View. Steady-state reads inspect volumes outside the serialized lock; a hold that expired
        or a write in doubt falls back to a reconciling pass under it."""
        target = Scope.model_validate(scope)
        modal_profile, environment, client, prefix = self._resolve(target)
        profiles = inspect_profiles(self.adapter, self.backend, prefix, client, create=True, environment=environment)
        current, rows, reconcile = self.backend.now(), {}, False
        with self.store._tx(read_only=True) as conn:
            for profile in profiles:
                row = self.store._db_get_profile_record(conn, self._key(profile), self.adapter.name) or self.adapter.models.Record()
                reconcile = reconcile or bool((row.lease and row.lease_until and current >= row.lease_until) or row.publication_digest)
                rows[profile.label] = row
        if reconcile:
            with self.store._lock:
                return self._snapshot(target).view(self.adapter)
        return build_pool_view(self.adapter, modal_profile, environment, target.testing, prefix, profiles, rows)
