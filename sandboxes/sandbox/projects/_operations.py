"""Factory Project membership and post-scaffold feature recording workflows."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sandbox.config_store import ConfigStoreError
from sandbox.projects._legacy import LEGACY_FEATURE_ID
from sandbox.projects._manifest import (
    FeatureConflictError,
    ProjectManifestError,
    ProjectManifestStore,
)
from sandbox.projects._receipts import InventoryReceipt, InventoryReceiptStore
from sandbox.projects._remote_store import open_project_record_store

LEGACY_NOTICE = (
    "The manifest still has a legacy `app-template` entry; run `modal-sandbox projects migrate-manifests` "
    "to translate it. It was left unchanged."
)


@dataclass(frozen=True)
class ScaffoldInventoryResult:
    registered: bool = False
    recorded_features: tuple[str, ...] = ()
    receipt_id: str | None = None
    skipped_reason: str | None = None
    notice: str | None = None


def record_scaffold_project(
    *,
    owner: str,
    config_owner: str,
    token: str,
    repo: str,
    created: bool,
    feature_entries: dict[str, dict[str, Any]] | None,
    project_commit: str | None,
    default_branch: str | None,
    manifest_store: ProjectManifestStore | None = None,
    receipt_store: InventoryReceiptStore | None = None,
) -> ScaffoldInventoryResult:
    """Enroll a newly created repo and record the scaffold's adopted features only after verification (ADR 0135).

    `feature_entries` maps each adopted feature id to its `version` and `verified_commit`; it is None when release
    identity, verification or the default-branch checks did not pass. All entries are written in one conditional
    write, and a failed write saves one receipt that retries exactly those entries.
    """
    if owner.lower() != config_owner.lower():
        return ScaffoldInventoryResult(skipped_reason="Automatic Factory Project inventory is scoped to GH_ORG_NAME.")
    if not created and not feature_entries:
        return ScaffoldInventoryResult(
            skipped_reason=(
                "No features were recorded because release identity, verification, or default-branch checks failed. "
                "Connect the repository first if it is not already a Factory Project."
            ),
        )

    manifests = manifest_store or ProjectManifestStore(open_project_record_store())
    receipts = receipt_store or InventoryReceiptStore()
    entries = feature_entries or {}
    existing_file = None
    expected: dict[str, dict[str, Any] | None] = {key: None for key in entries}
    notice = None
    try:
        existing_file, current = manifests.read(repo)
        if existing_file and current:
            expected = {key: current.features.get(key) for key in entries}
            notice = LEGACY_NOTICE if LEGACY_FEATURE_ID in current.features else None
        if not created and existing_file is None:
            return ScaffoldInventoryResult(skipped_reason="Repository is not connected; run projects connect first.")
        if existing_file is None:
            manifests.register(repo)
        if not entries:
            return ScaffoldInventoryResult(registered=True, notice=notice)
        manifests.set_features(repo, entries, expected=expected)
        return ScaffoldInventoryResult(registered=True, recorded_features=tuple(entries), notice=notice)
    except FeatureConflictError as exc:
        return ScaffoldInventoryResult(registered=bool(existing_file), skipped_reason=str(exc), notice=notice)
    except (ConfigStoreError, ProjectManifestError, OSError) as exc:
        receipt = (
            InventoryReceipt.create_many(
                owner=config_owner,
                repo=repo,
                entries=entries,
                expected=expected,
                project_commit=project_commit if entries else None,
                default_branch=default_branch if entries else None,
            )
            if entries
            else InventoryReceipt.create(
                owner=config_owner,
                repo=repo,
                feature_id=None,
                entry=None,
                expected_feature=None,
            )
        )
        receipts.save(receipt)
        return ScaffoldInventoryResult(
            registered=bool(existing_file),
            receipt_id=receipt.receipt_id,
            skipped_reason=f"Central Config Store update failed: {exc}",
            notice=notice,
        )
