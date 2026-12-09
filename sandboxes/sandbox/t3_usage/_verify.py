"""T3-reader comparisons for imported, merged, and preserved usage histories."""

from __future__ import annotations

from pathlib import Path
import tempfile
from typing import Any, Sequence

T3_BINARY = Path("/opt/t3/t3")

_TOKEN_METRIC_FIELDS = (
    "uncachedInputTokens",
    "cachedInputTokens",
    "cacheCreationTokens",
    "outputTokens",
    "reasoningTokens",
)


def _entry_metrics(entry: dict[str, Any]) -> dict[str, int]:
    """Flatten one T3 total entry into every token category plus records."""
    raw = entry.get("totals") if isinstance(entry.get("totals"), dict) else {}
    values = {field: int(raw.get(field, 0) or 0) for field in _TOKEN_METRIC_FIELDS}
    values["totalTokens"] = sum(values.values())
    values["records"] = int(entry.get("records", 0) or 0)
    return values


def _compare_totals(
    expected_by_mode: dict[str, dict[tuple[str, str, str], dict[str, Any]]],
    actual_by_mode: dict[str, dict[tuple[str, str, str], dict[str, Any]]],
    *,
    exact: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    mismatches: list[dict[str, Any]] = []
    modes_checked: dict[str, Any] = {}
    for mode, expected in expected_by_mode.items():
        actual = actual_by_mode.get(mode, {})
        mode_mismatches = []
        for key, exp_entry in sorted(expected.items()):
            act_entry = actual.get(key)
            if act_entry is None:
                mode_mismatches.append(
                    {
                        "key": list(key),
                        "expected": _entry_metrics(exp_entry),
                        "actual": None,
                    }
                )
                continue
            exp_values = _entry_metrics(exp_entry)
            act_values = _entry_metrics(act_entry)
            for metric, value in exp_values.items():
                actual_value = act_values[metric]
                mismatch = actual_value != value if exact else actual_value < value
                if mismatch:
                    mode_mismatches.append(
                        {
                            "key": list(key),
                            "metric": metric,
                            "expected": value,
                            "actual": actual_value,
                        }
                    )
                    break
        if exact:
            for key in sorted(set(actual) - set(expected)):
                mode_mismatches.append(
                    {
                        "key": list(key),
                        "metric": "unexpected",
                        "expected": None,
                        "actual": _entry_metrics(actual[key]),
                    }
                )
        mismatches.extend(mode_mismatches)
        modes_checked[mode] = {
            "expected_keys": len(expected),
            "actual_keys": len(actual),
        }
    return mismatches, modes_checked


def _query_totals_for_dir(
    usage_dir: Path, *, with_transcripts: bool
) -> dict[str, dict[tuple[str, str, str], dict[str, Any]]]:
    from scripts import t3_usage_harness, t3_usage_volume_migrate

    has_default, has_profile = t3_usage_volume_migrate._cache_mode_flags(usage_dir)
    modes = [
        m for m, enabled in ((False, has_default), (True, has_profile)) if enabled
    ] or [False]
    results: dict[str, dict[tuple[str, str, str], dict[str, Any]]] = {}
    with tempfile.TemporaryDirectory(prefix="t3-usage-check-") as tmp:
        scratch = Path(tmp)
        for profile_mode in modes:
            label = "profile" if profile_mode else "default"
            totals = t3_usage_volume_migrate._query_volume(
                usage_dir,
                scratch,
                with_transcripts=with_transcripts,
                profile_mode=profile_mode,
                has_profile=has_profile,
            )
            if not totals and (usage_dir / "conversations").is_dir():
                summary = t3_usage_harness.usage_totals(
                    cache_source=t3_usage_volume_migrate._prepare_merged_cache_dir(
                        usage_dir, scratch
                    ),
                    env_overrides={
                        "ANTIGRAVITY_DATA_DIR": str(usage_dir / "conversations"),
                        "OPENCODE_DATA_DIR": str(usage_dir / "opencode"),
                    },
                )
                totals = t3_usage_harness.provider_model_day_totals(summary)
            results[label] = totals
    return results


def verify_combined_usage(
    source_dirs: Sequence[Path],
    target_dir: Path,
    *,
    exact: bool = False,
) -> dict[str, Any]:
    """Checks target `(provider, model, day)` totals against combined imported source totals.

    Every token category and the record count are compared. ``exact`` additionally rejects
    extra buckets and inflated totals, which is how a staging merge proves repeated imports
    did not duplicate usage. The default is a preservation check: the target may contain
    older baseline buckets that are not part of the supplied sources.
    """
    if not T3_BINARY.is_file():
        return {
            "skipped": True,
            "reason": f"{T3_BINARY} not installed",
            "matched": None,
        }

    from ._migrate import import_usage_dirs

    with tempfile.TemporaryDirectory(prefix="t3-verify-src-") as tmp:
        expected_dir = Path(tmp) / "expected"
        import_usage_dirs(source_dirs, expected_dir, verify=False)
        expected_by_mode = _query_totals_for_dir(expected_dir, with_transcripts=True)
    actual_by_mode = _query_totals_for_dir(target_dir, with_transcripts=False)
    mismatches, modes_checked = _compare_totals(
        expected_by_mode, actual_by_mode, exact=exact
    )

    return {
        "skipped": False,
        "matched": len(mismatches) == 0,
        "exact": exact,
        "modes": modes_checked,
        "mismatches": mismatches[:25],
    }


__all__ = [
    "T3_BINARY",
    "_compare_totals",
    "_entry_metrics",
    "_query_totals_for_dir",
    "verify_combined_usage",
]
