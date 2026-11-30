"""Persistence of Sandbox Features records behind FactoryStateStore (ADR 0121)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging

from ._features import BOOTING_PREFIX, SandboxFeatures
from ._models import utc_now_iso

logger = logging.getLogger(__name__)

# Modal sandboxes live at most 24 hours, so a record this old describes a sandbox that is gone.
FEATURES_RETENTION = timedelta(days=3)


class SandboxFeatureStateMixin:
    """Store methods for the `sandbox_features` table; relies on SqlStateMixin transactions."""

    def record_sandbox_features(self, features: SandboxFeatures) -> SandboxFeatures:
        """Inserts or replaces the record for one sandbox and prunes records that outlived any sandbox."""
        self._validate_id(features.sandbox_id)
        with self._tx() as conn:
            saved = features.model_copy(update={"updated_at": utc_now_iso()})
            conn.execute(
                """
                INSERT INTO sandbox_features (sandbox_id, profile, status, created_at, updated_at, data_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(sandbox_id) DO UPDATE SET
                    profile = excluded.profile, status = excluded.status,
                    updated_at = excluded.updated_at, data_json = excluded.data_json
                """,
                (saved.sandbox_id, saved.profile, saved.status, saved.created_at, saved.updated_at, saved.model_dump_json()),
            )
            cutoff = (datetime.now(timezone.utc) - FEATURES_RETENTION).isoformat()
            conn.execute("DELETE FROM sandbox_features WHERE created_at < ?", (cutoff,))
            return saved

    def get_sandbox_features(self, sandbox_id: str | None) -> SandboxFeatures | None:
        """Loads one record; None for an unknown or malformed id."""
        if not sandbox_id:
            return None
        with self._tx(read_only=True) as conn:
            row = conn.execute("SELECT data_json FROM sandbox_features WHERE sandbox_id = ?", (sandbox_id,)).fetchone()
            return self._parse_features(row[0], sandbox_id) if row else None

    def list_sandbox_features(self) -> list[SandboxFeatures]:
        """Lists records newest first, including sandboxes still booting."""
        with self._tx(read_only=True) as conn:
            rows = conn.execute("SELECT sandbox_id, data_json FROM sandbox_features ORDER BY created_at DESC").fetchall()
            return [record for sandbox_id, raw in rows if (record := self._parse_features(raw, sandbox_id))]

    def _parse_features(self, raw: str, sandbox_id: str) -> SandboxFeatures | None:
        """A corrupt record is skipped, so one bad row cannot break the sandbox listing."""
        try:
            return self._parse_model(raw, SandboxFeatures, f"sandbox features {sandbox_id}")
        except RuntimeError:
            logger.warning("Skipping unreadable Sandbox Features record for %s", sandbox_id)
            return None

    def delete_sandbox_features(self, sandbox_id: str | None) -> bool:
        if not sandbox_id:
            return False
        with self._tx() as conn:
            return conn.execute("DELETE FROM sandbox_features WHERE sandbox_id = ?", (sandbox_id,)).rowcount > 0

    def begin_booting_sandbox(self, request_id: str, features: SandboxFeatures) -> SandboxFeatures:
        """Publishes a sandbox that a Launch Request is about to boot so later prompts can queue behind it."""
        booting_id = f"{BOOTING_PREFIX}{request_id}"
        with self._tx():
            booting = self.record_sandbox_features(features.model_copy(update={"sandbox_id": booting_id, "status": "booting"}))
            launch = self.get_launch(request_id)
            if launch is not None:
                self.update_app_if_current_request(launch.app_id, request_id, requested_sandbox_id=booting_id)
            return booting

    def promote_booting_sandbox(self, request_id: str, features: SandboxFeatures) -> SandboxFeatures:
        """Replaces the booting record with the real one and re-points workspaces that queued behind it."""
        booting_id = f"{BOOTING_PREFIX}{request_id}"
        with self._tx():
            ready = self.record_sandbox_features(features.model_copy(update={"status": "ready"}))
            self.delete_sandbox_features(booting_id)
            for app in self.list_apps():
                moved = {name: ready.sandbox_id for name in ("sandbox_id", "requested_sandbox_id") if getattr(app, name) == booting_id}
                if moved:
                    self.update_app(app.app_id, **moved)
            if self.get_launch(request_id) is not None:
                self.update_launch(request_id, created_sandbox_id=ready.sandbox_id)
            return ready

    def fail_booting_sandbox(self, request_id: str) -> None:
        """Withdraws a booting record; the workspace that owned it will boot afresh if relaunched."""
        booting_id = f"{BOOTING_PREFIX}{request_id}"
        with self._tx():
            self.delete_sandbox_features(booting_id)
            launch = self.get_launch(request_id)
            app = self.get_app(launch.app_id) if launch is not None else None
            if app is not None and app.requested_sandbox_id == booting_id:
                self.update_app_if_current_request(app.app_id, request_id, requested_sandbox_id=None)
