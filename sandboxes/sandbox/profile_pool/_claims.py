"""Sandbox Claims: granting a Profile to a launching sandbox, binding it to the sandbox, and giving it back."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from ._core import PoolCore
from ._models import Scope
from ._volumes import SandboxClaimFile


class ClaimVerbs(PoolCore):
    def claim_for_sandbox(self, scope: dict | Scope, *, name: str, app: str, expected_prefix: str | None = None) -> dict | None:
        """Atomically reserves a free sandbox Profile (A or C), preferring one with a saved login.

        Returns {label, prefix, environment, volume_id}, or None when every sandbox Profile is held.
        """
        target = Scope.model_validate(scope)
        with self.store._lock:
            snapshot = self._snapshot(target, expected_prefix=expected_prefix)
            choices = [slot for label, slot in snapshot.slots.items()
                       if label in self.adapter.sandbox_labels and self._free(slot)]
            choices.sort(key=lambda slot: not slot.profile.saved_login)
            if not choices:
                return None
            profile = choices[0].profile
            self._claim_file(profile, snapshot).write(name, app, None)
            return {"label": profile.label, "prefix": snapshot.prefix, "environment": snapshot.environment,
                    "volume_id": profile.volume.object_id}

    def _claim_for(self, scope: dict | Scope, label: str) -> tuple[SandboxClaimFile, Any]:
        if label not in self.adapter.sandbox_labels:
            raise ValueError(f"Only {self.adapter.title} Profiles A and C host sandboxes")
        _, environment, client, prefix = self._resolve(Scope.model_validate(scope))
        volume = self.backend.open_volume(f"{prefix}-{label.lower()}", client=client, environment=environment)
        return SandboxClaimFile(volume, self.backend, self.adapter, client, environment), volume

    def bind_sandbox(self, scope: dict | Scope, *, label: str, name: str, app: str, sandbox_id: str) -> bool:
        """Records the created sandbox's ID on its Sandbox Claim. False when the claim is no longer this launch's."""
        with self.store._lock:
            claim, _ = self._claim_for(scope, label)
            if not claim.free_or_held_by(name):
                return False
            claim.write(name, app, sandbox_id)
            return True

    def release_failed_launch(self, scope: dict | Scope, *, label: str, name: str) -> str:
        """Gives back this launch's claim when its sandbox was never created.

        free, in_use, reserving, cleared or unknown; another launch's claim, or a sandbox that may exist, is never cleared.
        """
        with self.store._lock:
            claim, _ = self._claim_for(scope, label)
            result, _ = claim.release(grace=timedelta(0), only=name)
            return result

    def refresh_claim(self, scope: dict | Scope, label: str) -> dict:
        """Operator refresh: clears a Sandbox Claim only when its sandbox is verifiably gone."""
        target = Scope.model_validate(scope)
        with self.store._lock:
            snapshot = self._snapshot(target)
            slot = self._slot(snapshot, label)
            if label not in self.adapter.sandbox_labels:
                raise ValueError(f"Only {self.adapter.title} Profiles A and C host sandboxes")
            if slot.row.lease or slot.row.publication_digest:
                raise ValueError(f"{self.adapter.title} {label} has a login or quota refresh in progress")
            result, owner = self._claim_file(slot.profile, snapshot).release()
            return {"label": label, "result": result, "owner": owner}
