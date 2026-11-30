"""Sandbox Claims: granting a Profile to a launching sandbox, binding it to the sandbox, and giving it back."""

from __future__ import annotations

from datetime import timedelta
import hashlib
import json
import os
from typing import Any

from ._core import PoolCore, Snapshot
from ._models import SandboxProfilePreview, Scope
from ._errors import ProfilePreviewChanged
from ._volumes import PoolProfile, SandboxClaimFile


class ClaimVerbs(PoolCore):
    def _sandbox_selection(self, target: Scope, expected_prefix: str | None = None
                           ) -> tuple[SandboxProfilePreview, Snapshot | None, PoolProfile | None]:
        snapshot, slot = None, None
        prefix = self.adapter.pool_prefix(os.environ.get(self.adapter.prefix_env, ""), target.testing)
        if expected_prefix is not None and expected_prefix != prefix:
            raise ValueError(f"{self.adapter.title} profile prefix differs from the Factory Backend configuration")
        if self.configured:
            snapshot = self._snapshot(target, expected_prefix=expected_prefix)
            modal_profile, environment = snapshot.modal_profile, snapshot.environment
            choices = [entry for label, entry in snapshot.slots.items()
                       if label in self.adapter.sandbox_labels and self._free(entry)]
            choices.sort(key=lambda entry: not entry.profile.saved_login)
            slot = choices[0] if choices else None
        else:
            modal_profile, environment, _ = self.backend.resolve_scope(target.profile)
        profile = slot.profile if slot else None
        saved_login = bool(profile and profile.saved_login)
        account = slot.row.account if saved_login else None
        # Bind review to scope, selected volume and the saved sign-in's revision, never its secrets.
        identity = [self.adapter.name, modal_profile, environment, target.testing, prefix,
                    profile.volume.object_id if profile else None, saved_login, account,
                    str(slot.row.last_login_at) if slot else None]
        preview = SandboxProfilePreview(
            configured=self.configured, label=profile.label if profile else None,
            saved_login=saved_login, account=account,
            fingerprint=hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
        )
        return preview, snapshot, profile

    def preview_for_sandbox(self, scope: dict | Scope) -> SandboxProfilePreview:
        """Inspect the next selection without placing a Sandbox Claim or Login Attempt hold."""
        with self.store._lock:
            return self._sandbox_selection(Scope.model_validate(scope))[0]

    def claim_for_sandbox(self, scope: dict | Scope, *, name: str, app: str, expected_prefix: str | None = None,
                          expected: SandboxProfilePreview | None = None) -> dict | None:
        """Atomically reserves a free sandbox Profile (A or C), preferring one with a saved login.

        Returns {label, prefix, environment, volume_id}, or None when every sandbox Profile is held.
        """
        target = Scope.model_validate(scope)
        with self.store._lock:
            preview, snapshot, profile = self._sandbox_selection(target, expected_prefix)
            if expected is not None and preview != expected:
                raise ProfilePreviewChanged(f"{self.adapter.title} profiles changed. Review the refreshed profiles and launch again.")
            if profile is None:
                return None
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
