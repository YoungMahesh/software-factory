"""Canonical provider roots for the T3 Code usage scan cache (ADR 0156 amendment, issue #381).

T3 Code 0.1.11 counts a cached entry only while its path lies inside a directory it scans, and it scans a
Sign-in's volume at the path the operating system resolves it to. That path differs between sandboxes
(`/root/.codex-profile` in a VM, `/__modal/volumes/<id>` under gVisor), so entries stored under one sandbox's
path are invisible to the next. The shared cache therefore keeps its keys under one canonical root per provider
and mode. A sandbox maps them to its own resolved scan root when it merges the cache at launch and back when it
writes its delta. Everything below the root is the transcript's own relative path and is never changed, so
entries from different Sign-ins union by that path.

Only the `files` keys move. `sources` and `coveredSince` are T3 Code's own bookkeeping and it rewrites them."""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import re
from typing import Any

# provider -> (variable naming the Sign-in root, directory T3 Code scans below a root, canonical Sign-in root).
# The default roots (`~/.codex`, `~/.claude`) are not here: a sandbox's home is /root, so those keys already agree.
PROVIDERS = {
    "codex": ("CODEX_HOME", "sessions", "/root/.codex-profile"),
    "claude": ("CLAUDE_CONFIG_DIR", "projects", "/root/.claude-profile"),
}
# Keys an earlier sandbox wrote under its resolved volume path, before the canonical roots existed.
_VOLUME_KEY = re.compile(r"^/__modal/volumes/[^/]+/(?P<directory>sessions|projects)(?P<rest>/.+)$")
_VOLUME_PROVIDER = {"sessions": "codex", "projects": "claude"}


def scan_roots(env: Mapping[str, str]) -> dict[str, str]:
    """`{canonical Sign-in root: the root this sandbox's T3 Code scans}`, leaving out roots that already agree."""
    roots: dict[str, str] = {}
    for variable, directory, profile in PROVIDERS.values():
        if signed_in := env.get(variable):
            resolved = str((Path(signed_in) / directory).resolve())
            if resolved != f"{profile}/{directory}":
                roots[f"{profile}/{directory}"] = resolved
    return roots


def _swap(key: str, mapping: Mapping[str, str]) -> str:
    """Replace the longest matching root prefix of `key`; a root only matches at a path boundary."""
    best = max((root for root in mapping if key == root or key.startswith(f"{root}/")), key=len, default=None)
    return key if best is None else mapping[best] + key[len(best):]


def _legacy_key(key: str, entry: Any) -> str:
    """Rewrite a key stored under a resolved volume path to its canonical Sign-in root."""
    match = _VOLUME_KEY.match(key) if key.startswith("/__modal/volumes/") else None
    if match is None:
        return key
    provider = _VOLUME_PROVIDER[match["directory"]]
    if not isinstance(entry, dict) or entry.get("p") != provider:
        return key
    _, directory, profile = PROVIDERS[provider]
    return f"{profile}/{directory}{match['rest']}"


def to_local(files: Mapping[str, Any], roots: Mapping[str, str]) -> dict[str, Any]:
    """Canonical keys to the keys this sandbox's T3 Code will count."""
    return {_swap(key, roots): entry for key, entry in files.items()}


def to_canonical(files: Mapping[str, Any], roots: Mapping[str, str]) -> dict[str, Any]:
    """Keys under this sandbox's scan roots, and legacy volume keys, to canonical keys."""
    reverse = {actual: canonical for canonical, actual in roots.items()}
    out: dict[str, Any] = {}
    for key, entry in files.items():
        moved = _swap(key, reverse)
        out[moved if moved != key else _legacy_key(key, entry)] = entry
    return out


def _with_files(doc: dict[str, Any], files: dict[str, Any]) -> dict[str, Any]:
    """`doc` itself when no key moved (the values are the same objects), else a copy with the new keys."""
    return doc if list(files) == list(doc["files"]) else {**doc, "files": files}


def localize(doc: dict[str, Any], roots: Mapping[str, str]) -> dict[str, Any]:
    """A cache document whose keys are the ones this sandbox's T3 Code counts."""
    files = doc.get("files")
    return doc if not roots or not isinstance(files, dict) else _with_files(doc, to_local(files, roots))


def canonicalize(doc: dict[str, Any], roots: Mapping[str, str] | None = None) -> dict[str, Any]:
    """A cache document with canonical keys; without `roots` only legacy volume keys are rewritten."""
    files = doc.get("files")
    return doc if not isinstance(files, dict) else _with_files(doc, to_canonical(files, roots or {}))
