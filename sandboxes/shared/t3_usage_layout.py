"""Marker gated per-sandbox T3 usage persistence helpers."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from typing import Any

MARKER = ".usage-layout"


def active(storage: Path) -> bool:
    marker = storage / MARKER
    return marker.is_file() and marker.read_text(errors="replace").strip() == "records-1"


def sandbox_name(env: dict[str, str] | None = None) -> str:
    values = env if env is not None else os.environ
    original = values.get("SANDBOX_NAME") or values.get("APP_NAME") or ""
    reduced = re.sub(r"[^A-Za-z0-9_-]", "", original)
    if not original or reduced != original:
        reduced = f"{reduced or 'sandbox'}-{hashlib.sha256(original.encode()).hexdigest()[:8]}"
    return reduced


def _cache_files(folder: Path) -> list[Path]:
    def version(path: Path) -> int:
        match = re.search(r"-v(\d+)", path.name)
        return int(match.group(1)) if match else -1
    return sorted(folder.glob("usage-scan-cache-v*.json"), key=version) if folder.is_dir() else []


def _version(path: Path) -> int:
    match = re.search(r"-v(\d+)", path.name)
    return int(match.group(1)) if match else -1


def _load(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _merge(caches: list[dict[str, Any]], covered: Any = None) -> dict[str, Any]:
    merged: dict[str, Any] = {"files": {}, "sources": [], "models": [], "sessions": []}
    for cache in caches:
        for path, entry in (cache.get("files") or {}).items():
            merged["files"][path] = entry
        for key in ("sources", "models", "sessions"):
            current = merged[key]
            for value in cache.get(key) or []:
                if value not in current:
                    current.append(value)
        merged["version"] = cache.get("version", merged.get("version"))
    if covered is not None:
        merged["coveredSince"] = covered
    return merged


def _atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    temp.write_text(json.dumps(value, separators=(",", ":"), sort_keys=True))
    temp.replace(path)


def _base(storage_cache: Path) -> Path | None:
    files = _cache_files(storage_cache)
    return files[-1] if files else None


def _merged_storage(storage_cache: Path, include_name: str | None = None) -> dict[str, Any]:
    base = _base(storage_cache)
    if not base:
        return {}
    base_data = _load(base)
    deltas = sorted((storage_cache / "deltas").glob("*.json"), key=lambda f: (f.stat().st_mtime_ns, f.name))
    inputs = [base_data]
    for delta in deltas:
        if delta.stem == include_name:
            continue
        data = _load(delta)
        if data.get("version") == base_data.get("version"):
            inputs.append(data)
    return _merge(inputs, base_data.get("coveredSince"))


def hydrate(syncer: Any, counts: dict[str, int]) -> None:
    base = _base(syncer.storage_cache)
    if base:
        merged = _merged_storage(syncer.storage_cache)
        baseline = _merged_storage(syncer.storage_cache, include_name=sandbox_name())
        local = _cache_files(syncer.userdata_dir)
        local_file = next((p for p in reversed(local) if _load(p).get("version") == merged.get("version")), None)
        if local_file:
            merged = _merge([merged, _load(local_file)], _load(local_file).get("coveredSince"))
        newer_local = next((p for p in reversed(local) if _version(p) > _version(base)), None)
        if newer_local:
            merged = _load(newer_local)
            baseline = merged
        else:
            target = syncer.userdata_dir / base.name
            _atomic_json(target, merged)
            counts["caches"] += 1
        _atomic_json(syncer.userdata_dir / f".usage-baseline-v{merged.get('version')}.json", baseline)
    rates = syncer.storage_cache / "usage-model-rates.json"
    if rates.is_file():
        target = syncer.userdata_dir / rates.name
        if not target.is_file() or rates.stat().st_mtime_ns > target.stat().st_mtime_ns:
            shutil.copy2(rates, target)
            counts["caches"] += 1
def sync(syncer: Any, counts: dict[str, int]) -> None:
    name = sandbox_name()
    for local in _cache_files(syncer.userdata_dir):
        data = _load(local)
        baseline_path = syncer.userdata_dir / f".usage-baseline-v{data.get('version')}.json"
        baseline = _load(baseline_path)
        if baseline.get("version") != data.get("version"):
            delta = data
        else:
            old_files = baseline.get("files") or {}
            changed = {key: val for key, val in (data.get("files") or {}).items() if old_files.get(key) != val}
            delta = {key: data[key] for key in ("version", "sources", "models", "sessions") if key in data}
            delta["files"] = changed
            for key in ("sources", "models", "sessions"):
                delta[key] = [v for v in data.get(key, []) if v not in baseline.get(key, [])]
        if delta.get("files") or any(delta.get(k) for k in ("sources", "models", "sessions")):
            _atomic_json(syncer.storage_cache / "deltas" / f"{name}.json", delta)
            counts["caches"] += 1
    _sync_opencode(syncer, counts, name)


def _sync_opencode(syncer: Any, counts: dict[str, int], name: str) -> None:
    import tempfile

    source = syncer.home_dir / ".local/share/opencode/opencode.db"
    if not source.is_file():
        return
    dest = syncer.storage_opencode / f"opencode-{name}.db"
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=dest.parent, suffix=".db")
    os.close(fd)
    try:
        with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as src, sqlite3.connect(temp_name) as dst:
            src.backup(dst)
        os.replace(temp_name, dest)
        counts["transcripts"] += 1
    finally:
        Path(temp_name).unlink(missing_ok=True)


def compact(storage_cache: Path) -> int:
    if not active(storage_cache.parent):
        return 0
    base = _base(storage_cache)
    if not base:
        return 0
    merged = _merged_storage(storage_cache)
    _atomic_json(base, merged)
    count = 0
    for delta in (storage_cache / "deltas").glob("*.json"):
        if _load(delta).get("version") == merged.get("version"):
            delta.unlink()
            count += 1
    return count


def details(storage: Path) -> tuple[int, int]:
    deltas = list((storage / "cache/deltas").glob("*.json"))
    opencode = list((storage / "opencode").glob("opencode-*.db"))
    return len(deltas), len(opencode)
