"""Verified staging merges for recovering T3 usage records without touching the live store."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Sequence

from ._migrate import import_usage_dirs
from ._verify import (
    T3_BINARY,
    _compare_totals,
    _query_totals_for_dir,
    verify_combined_usage,
)


def _usage_dir(path: Path | str) -> Path:
    """Accept either a usage directory or a state root containing ``t3-usage/``."""
    candidate = Path(path)
    nested = candidate / "t3-usage"
    if not (candidate / "cache").is_dir() and nested.is_dir():
        return nested
    return candidate


def repeat_import_unchanged(
    source_dirs: Sequence[Path | str], target_dir: Path | str
) -> dict[str, Any]:
    """Import the same sources again and prove every T3 total and record count is unchanged."""
    if not T3_BINARY.is_file():
        return {
            "skipped": True,
            "reason": f"{T3_BINARY} not installed",
            "matched": None,
        }
    target = Path(target_dir)
    before = _query_totals_for_dir(target, with_transcripts=False)
    import_usage_dirs([Path(path) for path in source_dirs], target, verify=False)
    after = _query_totals_for_dir(target, with_transcripts=False)
    mismatches, modes_checked = _compare_totals(before, after, exact=True)
    return {
        "skipped": False,
        "matched": len(mismatches) == 0,
        "modes": modes_checked,
        "mismatches": mismatches[:25],
    }


def merge_usage_dirs(
    baseline: Path | str | None,
    sources: Sequence[Path | str],
    target: Path | str,
    *,
    verify: bool = True,
) -> dict[str, Any]:
    """Copy a baseline store, import recovered sources, and verify preservation and idempotence.

    ``target`` must be a new staging directory, never the live store. Ambiguous same-path
    histories raise ``MergeConflict`` before the target is modified by the import.
    """
    target_path = Path(target)
    baseline_path = _usage_dir(baseline) if baseline is not None else None
    source_paths = [_usage_dir(path) for path in sources]
    protected = [path.resolve() for path in source_paths]
    if baseline_path is not None:
        protected.append(baseline_path.resolve())
    if target_path.resolve() in protected:
        raise ValueError(
            "The staging target must be separate from the baseline and sources."
        )
    if target_path.exists():
        shutil.rmtree(target_path)
    target_path.mkdir(parents=True)
    if baseline_path is not None and baseline_path.is_dir():
        shutil.copytree(baseline_path, target_path, dirs_exist_ok=True)

    summary = import_usage_dirs(source_paths, target_path, verify=False)
    if not verify:
        return summary

    expected_sources = (
        [baseline_path] if baseline_path is not None else []
    ) + source_paths
    preservation = verify_combined_usage(
        [path for path in expected_sources if path is not None],
        target_path,
        exact=True,
    )
    repeated = repeat_import_unchanged(source_paths, target_path)
    summary["verification"] = preservation
    summary["repeat_import"] = repeated
    summary["verified"] = bool(
        preservation.get("matched") is True and repeated.get("matched") is True
    )
    return summary


__all__ = ["merge_usage_dirs", "repeat_import_unchanged"]
