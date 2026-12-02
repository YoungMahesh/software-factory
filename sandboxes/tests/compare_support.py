"""Shared fixtures for Comparison tests: an invented report, and a config store that already holds a manifest."""

from __future__ import annotations

import copy
from typing import Any

from projects_support import MemoryConfigStore
from sandbox.config_store import StoredFile
from sandbox.projects._comparison_store import ComparisonStore
from sandbox.projects._manifest import serialize_manifest

REPO = "my-app"
COMMIT = "b" * 40
COMPARISON_PATH = f"projects/{REPO}/comparison.yml"
MANIFEST_PATH = f"projects/{REPO}/features.yml"

REPORT: dict[str, Any] = {
    "compared_commit": COMMIT,
    "areas": [
        {"area": "auth", "verdict": "project-better", "reason": "Sessions are revoked on password change.",
         "evidence": "A scenario: change the password, the old session stops working."},
        {"area": "web", "verdict": "differs-equal", "reason": "Health route answers with a different shape."},
        {"area": "docs", "verdict": "factory-better", "reason": "The factory guide is more complete."},
    ],
    "proposals": [
        {"area": "auth", "title": "Revoke sessions on password change", "criterion": "safer-default",
         "evidence": "After a password change the old session still works; a test shows it.",
         "generality": "Every project that signs people in has passwords that change."},
        {"area": "web", "title": "Add a request id to health", "criterion": "contracts",
         "evidence": "A request id helps correlate a failed probe with the server log.",
         "generality": "Every hosted app exposes the health route."},
    ],
}
AUTH_ID = "auth-revoke-sessions-on-password-change"
WEB_ID = "web-add-a-request-id-to-health"


def make_report(**changes: Any) -> dict[str, Any]:
    report = copy.deepcopy(REPORT)
    report.update(changes)
    return report


def proposal(**changes: Any) -> dict[str, Any]:
    return {**copy.deepcopy(REPORT["proposals"][0]), **changes}


def connected_store() -> tuple[MemoryConfigStore, ComparisonStore]:
    """A config store holding the project's manifest, and a Comparison store over it."""
    memory = MemoryConfigStore()
    memory.files[MANIFEST_PATH] = StoredFile(MANIFEST_PATH, serialize_manifest({}), "manifest-sha")
    return memory, ComparisonStore(memory)
