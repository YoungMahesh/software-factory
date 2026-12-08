"""The dashboard projection of the one Automation Run lifecycle table (ADR 0148, ADR 0155)."""

from __future__ import annotations

import json
from pathlib import Path

from ._models import RUN_LIFECYCLE

DASHBOARD_LIFECYCLE_REL_PATH = Path(
    "dashboard/packages/types/src/automation-run-lifecycle.json"
)


def lifecycle_manifest() -> list[dict]:
    """One row per RunLifecycle entry, in RunStatus order."""
    return [
        {
            "status": row.status,
            "active": row.active,
            "terminal": row.terminal,
            "worker_slot": row.worker_slot,
            "resumable": row.resumable,
            "session_state": row.session_state,
        }
        for row in RUN_LIFECYCLE
    ]


def render_lifecycle_json() -> str:
    """Render the canonical JSON projection consumed by the Factory Dashboard."""
    return json.dumps(lifecycle_manifest(), indent=2) + "\n"


def check_dashboard_lifecycle(repo_root: Path) -> str | None:
    """Return a drift message when the checked-in dashboard projection is stale."""
    target = repo_root / DASHBOARD_LIFECYCLE_REL_PATH
    expected = render_lifecycle_json()
    if not target.is_file():
        return (
            f"{DASHBOARD_LIFECYCLE_REL_PATH}: missing-file "
            "(run python -m sandbox.automations)"
        )
    if target.read_text(encoding="utf-8") != expected:
        return (
            f"{DASHBOARD_LIFECYCLE_REL_PATH}: stale (run python -m sandbox.automations)"
        )
    return None


def write_dashboard_lifecycle(repo_root: Path) -> bool:
    """Write the generated projection; return True when the file changed."""
    target = repo_root / DASHBOARD_LIFECYCLE_REL_PATH
    expected = render_lifecycle_json()
    if target.is_file() and target.read_text(encoding="utf-8") == expected:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(expected, encoding="utf-8")
    return True
