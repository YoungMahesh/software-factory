"""What one Profile Volume says: its saved login, and the Sandbox Claim recorded in owner.json.

Only the Profile Pool writes owner.json, always inside a pool transition, so a claim is never raced by a
caller. Liveness comes from the backend, so these rules are the same for every provider and test.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
import io
import json
from pathlib import PurePosixPath
from typing import Any

import modal

from ._adapter import ProviderAdapter
from ._backend import ABSENT, FINISHED, MISMATCHED, RUNNING, UNKNOWN, PoolBackend

OWNER_PATH = "/owner.json"
# Reservations are stamped before the sandbox exists. A refresh must not treat one as stale inside this window,
# but a launch that dies before creating its sandbox is rolled back at once, so only a crash leaves one behind.
RESERVATION_GRACE = timedelta(minutes=5)


@dataclass
class PoolProfile:
    label: str
    volume: Any
    saved_login: bool
    state: str
    sandbox_name: str | None
    clearable_at: datetime | None = None
    role: str = "sandbox"

    def status(self) -> dict:
        return {
            "profile": self.label, "saved_login": self.saved_login, "state": self.state,
            "sandbox": self.sandbox_name,
            "clearable_at": self.clearable_at.isoformat() if self.clearable_at else None,
            "role": self.role,
        }


class SandboxClaimFile:
    """The Sandbox Claim on one Profile Volume."""

    def __init__(self, volume: Any, backend: PoolBackend, adapter: ProviderAdapter, client: Any, environment: str | None):
        self.volume, self.backend, self.adapter = volume, backend, adapter
        self.client, self.environment = client, environment

    def _read(self) -> dict | None:
        try:
            return json.loads(b"".join(self.volume.read_file(OWNER_PATH)))
        except FileNotFoundError:
            return None

    def _reserved_recently(self, owner: dict, grace: timedelta) -> bool:
        stamp = owner.get("reserved_at")
        if not isinstance(stamp, str):
            return False
        # A zero grace disables protection even when clock skew puts the stamp in the future.
        return grace > timedelta(0) and self.backend.now() - datetime.fromisoformat(stamp) < grace

    def _liveness(self, owner: dict) -> str:
        return self.backend.sandbox_liveness(owner, client=self.client, environment=self.environment,
                                             tag=self.adapter.attempt_tag)

    def state(self) -> tuple[str, str | None]:
        """(state, owner name). Besides available, in use and unknown, a claim whose sandbox is missing is
        reserving (a launch may still be creating it) or stale (nothing is left to wait for)."""
        name = None
        try:
            owner = self._read()
            if owner is None:
                return "available", None
            name = owner["name"]
            if not isinstance(name, str) or not name:
                return "unknown", None
            liveness = self._liveness(owner)
            if liveness == ABSENT:
                return ("reserving" if not owner.get("id") and self._reserved_recently(owner, RESERVATION_GRACE)
                        else "stale"), name
            if liveness == RUNNING:
                return "in use", name
            return ("available", None) if liveness == FINISHED else ("unknown", name)
        except (KeyError, ValueError, TypeError, modal.exception.Error):
            return "unknown", name if isinstance(name, str) else None

    def clearable_at(self) -> datetime | None:
        """When a still-reserving claim stops being protected from a refresh, or None if it cannot be read."""
        try:
            return datetime.fromisoformat(self._read()["reserved_at"]) + RESERVATION_GRACE
        except (KeyError, ValueError, TypeError, OSError, modal.exception.Error):
            return None

    def release(self, *, grace: timedelta = RESERVATION_GRACE, only: str | None = None) -> tuple[str, str | None]:
        """Clears the claim only when its sandbox is verifiably absent or finished.

        A reservation younger than grace is kept, and with `only` set so is any claim held by another name.
        Returns (result, owner name); result is free, in_use, reserving, cleared, or unknown.
        """
        try:
            owner = self._read()
        except (modal.exception.Error, OSError, ValueError, TypeError):
            return "unknown", None
        if owner is None:
            return "free", None
        name = None
        try:
            name = owner["name"]
            if not isinstance(name, str) or not name:
                return "unknown", None
            if only is not None and name != only:
                return "unknown", name
            liveness = self._liveness(owner)
            if liveness == ABSENT and not owner.get("id") and self._reserved_recently(owner, grace):
                return "reserving", name
            if liveness in (MISMATCHED, UNKNOWN):
                return "unknown", name
            if liveness == RUNNING:
                return "in_use", name
            self.volume.remove_file(OWNER_PATH)
        except (KeyError, ValueError, TypeError, modal.exception.Error, OSError):
            return "unknown", name if isinstance(name, str) else None
        return "cleared", name

    def free_or_held_by(self, name: str) -> bool:
        """True when the claim is absent or already carries `name`; an unreadable claim is never overwritten."""
        try:
            owner = self._read()
        except (KeyError, ValueError, TypeError, OSError, modal.exception.Error):
            return False
        return owner is None or owner.get("name") == name

    def write(self, name: str, app: str, sandbox_id: str | None = None) -> None:
        record = {"name": name, "app": app, "id": sandbox_id}
        if sandbox_id is None:
            record["reserved_at"] = self.backend.now().isoformat()
        with self.volume.batch_upload(force=True) as upload:
            upload.put_file(io.BytesIO(json.dumps(record).encode()), OWNER_PATH, mode=0o600)


def inspect_profile(adapter: ProviderAdapter, backend: PoolBackend, prefix: str, label: str, client: Any, *,
                    environment: str | None, create: bool) -> PoolProfile:
    role = "quota refresher" if label == adapter.refresher_label else "sandbox"
    volume = backend.open_volume(f"{prefix}-{label.lower()}", client=client, environment=environment, create=create)
    clearable_at = None
    try:
        volume.hydrate()
        try:
            saved = any(PurePosixPath(entry.path).name == PurePosixPath(adapter.auth_file).name
                        for entry in volume.listdir(adapter.auth_file))
        except (FileNotFoundError, modal.exception.NotFoundError):
            saved = False
        claim = SandboxClaimFile(volume, backend, adapter, client, environment)
        state, name = claim.state()
        if state == "reserving":
            clearable_at = claim.clearable_at()
    except modal.exception.NotFoundError:
        state, name, saved = "not created", None, False
    except (modal.exception.Error, OSError):
        state, name, saved = "unknown", None, False
    return PoolProfile(label, volume, saved, state, name, clearable_at, role)


def inspect_profiles(adapter: ProviderAdapter, backend: PoolBackend, prefix: str, client: Any = None, *,
                     create: bool = False, environment: str | None = None) -> list[PoolProfile]:
    """Inspects every Profile Volume of one pool concurrently; no prefix means no pool."""
    if not prefix:
        return []
    with ThreadPoolExecutor(max_workers=len(adapter.labels)) as executor:
        return list(executor.map(
            lambda label: inspect_profile(adapter, backend, prefix, label, client, environment=environment, create=create),
            adapter.labels,
        ))
