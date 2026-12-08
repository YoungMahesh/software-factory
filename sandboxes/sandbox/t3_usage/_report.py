"""Cached T3 Code usage reports for the Factory Dashboard.

The Factory Host store keeps T3 Code's own `records-1` artifacts. T3 Code remains
the only reader of those records: a report stages a consistent copy, starts a
throwaway T3 server through `scripts.t3_usage_harness`, and aggregates the
returned `(provider, model, day)` buckets. This preserves T3 Code's decoding,
retention and deduplication rules (ADRs 0156 and 0169).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from shared import t3_usage_layout, t3_usage_roots

from ._store import T3UsageStore


TOKEN_FIELDS = (
    ("input_tokens", "uncachedInputTokens"),
    ("cached_input_tokens", "cachedInputTokens"),
    ("cache_creation_tokens", "cacheCreationTokens"),
    ("output_tokens", "outputTokens"),
    ("reasoning_tokens", "reasoningTokens"),
)
# The default provider roots are distinct from the canonical Sign-in roots. A
# development sandbox uses one mode at a time, but the host store holds both.
_DEFAULT_ROOTS = {
    "/root/.claude": "/root/.claude-profile",
    "/root/.codex": "/root/.codex-profile",
}
_PROFILE_ROOTS = {
    "/root/.claude-profile": ("CLAUDE_CONFIG_DIR", ".claude-profile"),
    "/root/.codex-profile": ("CODEX_HOME", ".codex-profile"),
}

_REPORT_LOCKS_GUARD = threading.Lock()
_REPORT_LOCKS: dict[Path, threading.RLock] = {}

SummaryReader = Callable[[Path | None, Path, str], dict[str, Any]]


class T3UsageReportError(RuntimeError):
    """Raised when a report cannot be calculated from the host usage store."""


class T3UsageTimeZoneError(ValueError):
    """Raised when a report time zone is not a known IANA zone."""


def _lock_for(path: Path) -> threading.RLock:
    resolved = path.resolve()
    with _REPORT_LOCKS_GUARD:
        lock = _REPORT_LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _REPORT_LOCKS[resolved] = lock
        return lock


def normalize_time_zone(value: str | None) -> str:
    """Return a valid IANA time zone name, defaulting to UTC."""
    candidate = (value or "UTC").strip() or "UTC"
    try:
        ZoneInfo(candidate)
    except (ZoneInfoNotFoundError, ValueError):
        raise T3UsageTimeZoneError(f"Unknown time zone: {candidate!r}") from None
    return candidate


def combine_provider_roots(merged: dict[str, Any]) -> dict[str, Any]:
    """Union default and Sign-in cache keys by transcript path.

    Both roots can hold the same Claude or Codex transcript. T3 Code counts only
    the root it scans, so a single combined query maps default keys onto the
    canonical Sign-in roots and keeps the Sign-in entry when both exist.
    """
    files = merged.get("files")
    if not isinstance(files, dict):
        return merged
    combined: dict[str, Any] = {
        key: entry
        for key, entry in files.items()
        if not any(key == root or key.startswith(f"{root}/") for root in _DEFAULT_ROOTS)
    }
    for source, target in _DEFAULT_ROOTS.items():
        for key, entry in files.items():
            if key == source or key.startswith(f"{source}/"):
                combined.setdefault(target + key[len(source) :], entry)
    return {**merged, "files": combined}


def aggregate_buckets(buckets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group T3 buckets by provider, model and day with stable token field names."""
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for bucket in buckets:
        key = (
            str(bucket.get("provider", "")),
            str(bucket.get("model", "")),
            str(bucket.get("day", "")),
        )
        entry = grouped.setdefault(
            key,
            {
                "provider": key[0],
                "model": key[1],
                "day": key[2],
                "totals": {name: 0 for name, _ in TOKEN_FIELDS},
                "cost_usd": 0.0,
                "records": 0,
                "unpriced_records": 0,
                "unpriced_tokens": 0,
            },
        )
        raw_totals = bucket.get("totals")
        if isinstance(raw_totals, dict):
            for name, source in TOKEN_FIELDS:
                entry["totals"][name] += int(raw_totals.get(source, 0) or 0)
        entry["cost_usd"] += float(bucket.get("costUsd", 0.0) or 0.0)
        entry["records"] += int(bucket.get("records", 0) or 0)
        entry["unpriced_records"] += int(bucket.get("unpricedRecords", 0) or 0)
        entry["unpriced_tokens"] += int(bucket.get("unpricedTokens", 0) or 0)

    for entry in grouped.values():
        entry["cost_usd"] = round(entry["cost_usd"], 9)
    return sorted(
        grouped.values(),
        key=lambda item: (item["day"], item["provider"], item["model"]),
    )


def _stage_data(root: Path, scratch: Path) -> Path:
    """Hard-link the SQLite usage inputs so T3 never writes into the live store."""
    data_dir = scratch / "data"
    for subdir in ("conversations", "opencode"):
        source_dir = root / subdir
        target_dir = data_dir / subdir
        target_dir.mkdir(parents=True)
        if not source_dir.is_dir():
            continue
        for source in sorted(source_dir.iterdir()):
            if (
                not source.is_file()
                or source.suffix != ".db"
                or source.stat().st_size <= 0
            ):
                continue
            target = target_dir / source.name
            try:
                os.link(source, target)
            except OSError:
                shutil.copy2(source, target)
    return data_dir


def _stage_cache(root: Path, scratch: Path) -> Path | None:
    merged = t3_usage_layout._merged_storage(root / "cache")
    version = merged.get("version")
    cache_dir = scratch / "cache"
    cache_dir.mkdir()
    if version is not None and isinstance(merged.get("files"), dict):
        merged = combine_provider_roots(t3_usage_roots.canonicalize(merged))
        t3_usage_layout._atomic_json(
            cache_dir / f"usage-scan-cache-v{version}.json", merged
        )
    rates = root / "cache" / "usage-model-rates.json"
    if rates.is_file():
        shutil.copy2(rates, cache_dir / rates.name)
    return cache_dir if any(cache_dir.iterdir()) else None


def _has_usage_inputs(root: Path) -> bool:
    if any((root / "cache").glob("usage-scan-cache-v*.json")):
        return True
    for subdir in ("cache/deltas", "conversations", "opencode"):
        directory = root / subdir
        if directory.is_dir() and any(path.is_file() for path in directory.iterdir()):
            return True
    return False


def _default_summary_reader(
    cache_dir: Path | None, data_dir: Path, time_zone: str
) -> dict[str, Any]:
    from scripts import t3_usage_harness

    return t3_usage_harness.usage_totals(
        cache_source=cache_dir,
        provider_roots=_PROFILE_ROOTS,
        env_overrides={
            "ANTIGRAVITY_DATA_DIR": str(data_dir / "conversations"),
            "OPENCODE_DATA_DIR": str(data_dir / "opencode"),
        },
        time_zone=time_zone,
        minimal_env=True,
    )


def _empty_report(time_zone: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "time_zone": time_zone,
        "layout": t3_usage_layout.LAYOUT_NAME,
        "buckets": [],
    }


class T3UsageReportService:
    """Builds and caches one dashboard report from the host usage store."""

    def __init__(
        self,
        store: T3UsageStore | Path | str,
        *,
        cache_path: Path | str | None = None,
        summary_reader: SummaryReader | None = None,
    ) -> None:
        self.store = store if isinstance(store, T3UsageStore) else T3UsageStore(store)
        self.cache_path = (
            Path(cache_path)
            if cache_path is not None
            else self.store.state_root / "t3-usage-report" / "report.json"
        )
        self._lock = _lock_for(self.store.root)
        self._summary_reader = summary_reader or _default_summary_reader

    def load(self) -> dict[str, Any] | None:
        """Return the last successfully written report, or None when there is none."""
        try:
            report = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if (
            not isinstance(report, dict)
            or not isinstance(report.get("generated_at"), str)
            or not isinstance(report.get("time_zone"), str)
            or not isinstance(report.get("buckets"), list)
        ):
            return None
        return report

    def refresh(self, *, time_zone: str = "UTC") -> dict[str, Any]:
        """Calculate a new report and replace the cache only after it succeeds."""
        zone = normalize_time_zone(time_zone)
        with self._lock:
            if not _has_usage_inputs(self.store.root):
                report = _empty_report(zone)
            else:
                # Keep scratch on the state volume so reading the large SQLite
                # inputs can hard-link instead of copying them across mounts.
                self.store.state_root.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(
                    prefix=".t3-usage-report-", dir=self.store.state_root
                ) as temporary:
                    scratch = Path(temporary)
                    with self.store._lock:
                        cache_dir = _stage_cache(self.store.root, scratch)
                        data_dir = _stage_data(self.store.root, scratch)
                    summary = self._summary_reader(cache_dir, data_dir, zone)
                raw_buckets = summary.get("buckets") if isinstance(summary, dict) else None
                report = {
                    "schema_version": 1,
                    "generated_at": datetime.now(timezone.utc)
                    .isoformat(timespec="seconds")
                    .replace("+00:00", "Z"),
                    "time_zone": zone,
                    "layout": t3_usage_layout.LAYOUT_NAME,
                    "buckets": aggregate_buckets(raw_buckets if isinstance(raw_buckets, list) else []),
                }
            t3_usage_layout._atomic_json(self.cache_path, report)
            return report


__all__ = [
    "T3UsageReportError",
    "T3UsageReportService",
    "T3UsageTimeZoneError",
    "aggregate_buckets",
    "combine_provider_roots",
    "normalize_time_zone",
]
