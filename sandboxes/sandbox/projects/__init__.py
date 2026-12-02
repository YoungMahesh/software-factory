"""Factory Project registration and feature inventory.

The names below load on first use: the registry and payload sync modules need only the standard library, and
`create-app` imports them for a local scaffold that must not need the manifest store's dependencies (PyYAML).
"""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS = {
    "FeatureConflictError": "_manifest",
    "ProjectManifest": "_manifest",
    "ProjectManifestError": "_manifest",
    "ProjectManifestStore": "_manifest",
    "parse_manifest": "_manifest",
    "serialize_manifest": "_manifest",
    "validate_repo_name": "_manifest",
    "ComparisonError": "_comparison",
    "ComparisonReport": "_comparison",
    "parse_report": "_comparison",
    "ComparisonStore": "_comparison_store",
    "ScaffoldInventoryResult": "_operations",
    "record_scaffold_project": "_operations",
    "InventoryReceipt": "_receipts",
    "InventoryReceiptStore": "_receipts",
}


def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(f"{__name__}.{module}"), name)


__all__ = sorted(_EXPORTS)
