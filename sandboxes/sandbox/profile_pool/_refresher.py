"""The Quota Refresher hold: one time-limited lease on Profile B, with fenced write-back of rotated credentials."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from uuid import uuid4

import modal

from ._core import PoolCore
from ._errors import PoolError, ProfileUnavailable, SavedLoginMissing, SavedLoginUnreadable
from ._models import QUOTA_PREFIX, Scope
from ._volumes import SandboxClaimFile

REFRESHER_LEASE = timedelta(minutes=12)


class RefresherHold:
    """B's credential files as read at claim time; `rotate` stages files the provider changed for write-back."""

    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.rotated: dict[str, bytes] | None = None

    def rotate(self, files: dict[str, bytes]) -> None:
        self.rotated = dict(files)


class RefresherVerbs(PoolCore):
    def _quota_claim(self) -> dict:
        target = Scope()
        label = self.adapter.refresher_label
        with self.store._lock:
            snapshot = self._snapshot(target)
            slot = self._slot(snapshot, label)
            if not self._free(slot):
                raise ProfileUnavailable(f"{self.adapter.title} {label} is unavailable: active or unknown owner, or login in progress")
            token = QUOTA_PREFIX + uuid4().hex
            slot.row.lease, slot.row.lease_until = token, self.backend.now() + REFRESHER_LEASE
            self._save(slot.key, slot.row)
            return {"token": token, "profile": snapshot.modal_profile, "environment": snapshot.environment,
                    "prefix": snapshot.prefix, "volume_id": slot.profile.volume.object_id}

    def _held_slot(self, scope: dict, token: str):
        snapshot = self._snapshot(Scope.model_validate(scope))
        slot = snapshot.slots[self.adapter.refresher_label]
        if slot.row.lease != token or not (slot.row.lease or "").startswith(QUOTA_PREFIX):
            raise ValueError("Quota profile reservation is no longer valid")
        return slot

    def _quota_publish(self, scope: dict, token: str, files: dict[str, bytes]) -> bool:
        label = self.adapter.refresher_label
        with self.store._lock:
            slot = self._held_slot(scope, token)
            if slot.profile.state != "available":
                raise ValueError(f"{self.adapter.title} {label} ownership changed; credentials were not written back")
            row, deadline = slot.row, slot.row.lease_until
            self._record_intent(slot, "quota", files)
            self._save(slot.key, row)
            try:
                self._upload(slot.profile.volume, files)
            except Exception:
                raise ValueError(f"Refreshed credential save is uncertain; {self.adapter.title} {label} remains reserved") from None
            row.publication_kind = row.publication_digest = None
            row.lease_until = deadline
            self._save(slot.key, row)
            return True

    def _quota_release(self, scope: dict, token: str) -> bool:
        with self.store._lock:
            slot = self._held_slot(scope, token)
            if slot.row.publication_digest:
                return False
            slot.row.lease = slot.row.lease_until = None
            self._save(slot.key, slot.row)
            return True

    def _read_refresher_files(self, claim: dict) -> dict[str, bytes]:
        adapter, label = self.adapter, self.adapter.refresher_label
        try:
            _, environment, client = self.backend.resolve_scope(claim["profile"])
            volume = self.backend.open_volume(f"{claim['prefix']}-{label.lower()}", client=client, environment=claim["environment"])
            volume.hydrate()
            if volume.object_id != claim["volume_id"]:
                raise ProfileUnavailable(f"{adapter.title} {label} reservation targets a different Modal workspace")
            state, _ = SandboxClaimFile(volume, self.backend, adapter, client, claim["environment"]).state()
            if state != "available":
                raise ProfileUnavailable(f"{adapter.title} {label} still has an active or unknown sandbox owner; release it before refreshing")
            files = {adapter.auth_file: b"".join(volume.read_file(adapter.auth_file))}
        except PoolError:
            raise
        except (FileNotFoundError, modal.exception.NotFoundError):
            raise SavedLoginMissing(f"{adapter.title} {label}'s saved login could not be read") from None
        except (modal.exception.Error, OSError):
            raise SavedLoginUnreadable(f"{adapter.title} {label}'s saved login could not be read") from None
        if adapter.config_file:
            try:
                files[adapter.config_file] = b"".join(volume.read_file(adapter.config_file))
            except (FileNotFoundError, modal.exception.NotFoundError):
                pass
        return files

    @contextmanager
    def refresher_hold(self):
        """Holds Profile B for the Quota Refresher; yields a RefresherHold.

        Rotated credentials are written back through the pool even when the body fails. A body error always
        wins: a rejected write-back only surfaces when the body itself succeeded.
        """
        try:
            claim = self._quota_claim()
        except PoolError:
            raise
        except ValueError as exc:
            raise ProfileUnavailable(str(exc)) from None
        token, scope = claim["token"], {"profile": claim["profile"], "testing": False}
        hold, body_failed, publish_error = None, False, None
        try:
            hold = RefresherHold(self._read_refresher_files(claim))
            yield hold
        except BaseException:
            body_failed = True
            raise
        finally:
            if hold is not None and hold.rotated:
                changed = {path: data for path, data in hold.rotated.items() if hold.files.get(path) != data}
                if changed:
                    try:
                        self._quota_publish(scope, token, changed)
                    except ValueError:
                        publish_error = ProfileUnavailable(
                            f"{self.adapter.title} {self.adapter.refresher_label} reservation changed; "
                            "refreshed credentials were not written back")
            try:
                self._quota_release(scope, token)
            except ValueError:
                pass  # An expired claim must never release its successor.
            if publish_error and not body_failed:
                raise publish_error
