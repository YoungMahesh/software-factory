"""Adds Sandbox Features and workspace counts to the sandbox listing the Builder filters (ADR 0121)."""

from __future__ import annotations

from collections import Counter
from typing import Any

from ._coordination import _stale
from ._hosting import SANDBOX_BOOT_STALE_SECS
from ._store import FactoryStateStore


def enrich_sandbox_listing(
    store: FactoryStateStore,
    sandboxes: list[dict[str, Any]],
    *,
    profile: str | None = None,
) -> list[dict[str, Any]]:
    """Returns the listing with `features` and `workspace_count` on every sandbox, plus sandboxes still booting.

    A booting sandbox has no Modal handle yet, so it is appended as a synthetic entry flagged `booting`.
    """
    records = {record.sandbox_id: record for record in store.list_sandbox_features()}
    hosted: Counter[str] = Counter()
    for app in store.list_apps():
        hosted.update({app.sandbox_id, app.requested_sandbox_id} - {None})

    listed = [
        {
            **sandbox,
            "features": records[sandbox["id"]].model_dump() if sandbox["id"] in records else None,
            "workspace_count": hosted[sandbox["id"]],
        }
        for sandbox in sandboxes
    ]
    for record in records.values():
        if record.status != "booting" or _stale(record.updated_at, SANDBOX_BOOT_STALE_SECS):
            continue
        if profile and profile != "all" and record.profile != profile:
            continue
        listed.append({
            "id": record.sandbox_id, "name": record.sandbox_name or "Booting sandbox", "running": False,
            "booting": True, "exit_code": None, "app_name": record.app_name, "profile": record.profile,
            "created_at": record.created_at, "features": record.model_dump(),
            "workspace_count": hosted[record.sandbox_id],
        })
    return listed
