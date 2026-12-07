"""Authoritative Factory Host store for ADR 0156 `records-1` T3 Code usage history."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile
import tempfile
import threading
import time
from typing import Any

from sandbox.age_passphrase import NotDecryptable, check_passphrase, decrypt, encrypt, looks_encrypted
from shared import t3_usage_layout, t3_usage_slim

from ._tokens import validate_writer_id

SCAN_CACHE_RE = re.compile(r"^usage-scan-cache-v\d+\.json$")
JSON_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}\.json$")
SQLITE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}\.db$")
OPENCODE_NAME_RE = re.compile(r"^opencode(?:-[A-Za-z0-9._-]+)?\.db$")
SQLITE_HEADER = b"SQLite format 3\x00"
MAX_JSON_BYTES = 64 * 1024 * 1024
MAX_SQLITE_BYTES = 256 * 1024 * 1024

_LOCKS_GUARD = threading.Lock()
_ROOT_LOCKS: dict[Path, threading.RLock] = {}


class PayloadTooLargeError(ValueError):
    """Raised when an uploaded T3 usage artifact exceeds the store size cap."""


def _lock_for(path: Path) -> threading.RLock:
    resolved = path.resolve()
    with _LOCKS_GUARD:
        lock = _ROOT_LOCKS.get(resolved)
        if lock is None:
            lock = threading.RLock()
            _ROOT_LOCKS[resolved] = lock
        return lock


def _normalize_rel_path(rel_path: str) -> tuple[str, ...]:
    raw = (rel_path or "").strip()
    if not raw or "\\" in raw or "\x00" in raw:
        raise ValueError(f"Invalid path: {rel_path!r}")
    parts = tuple(raw.lstrip("/").split("/"))
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Invalid path: {rel_path!r}")
    return parts


def _validate_json_dict(data: bytes) -> None:
    if len(data) > MAX_JSON_BYTES:
        raise PayloadTooLargeError(f"JSON payload exceeds {MAX_JSON_BYTES} bytes")
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON payload: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("JSON payload must be an object")


def _validate_sqlite_bytes(data: bytes, *, allowed_tables: frozenset[str] | None = None) -> None:
    if len(data) > MAX_SQLITE_BYTES:
        raise PayloadTooLargeError(f"SQLite payload exceeds {MAX_SQLITE_BYTES} bytes")
    if not data.startswith(SQLITE_HEADER):
        raise ValueError("Payload is not a valid SQLite database")
    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            conn = sqlite3.connect(f"file:{tmp.name}?mode=ro", uri=True)
            try:
                row = conn.execute("PRAGMA quick_check").fetchone()
                if not row or row[0] != "ok":
                    raise ValueError(f"SQLite integrity check failed: {row}")
                if allowed_tables is not None:
                    rows = conn.execute(
                        "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                    found = {str(r[0]) for r in rows}
                    disallowed = found - allowed_tables
                    if disallowed:
                        raise PermissionError(
                            f"Conversation DB contains un-slimmed tables: {sorted(disallowed)}"
                        )
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            raise ValueError(f"Corrupt SQLite payload: {exc}") from exc


def _atomic_write_bytes(dest: Path, data: bytes, *, mtime_ns: int | None = None, mode: int | None = None) -> int:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.tmp-", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(tmp_path, mode)
        if mtime_ns is not None:
            os.utime(tmp_path, ns=(mtime_ns, mtime_ns))
        os.replace(tmp_path, dest)
        return dest.stat().st_mtime_ns
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _readable_files_under(root: Path) -> list[tuple[str, Path]]:
    items: list[tuple[str, Path]] = []
    marker = root / t3_usage_layout.MARKER
    if marker.is_file():
        items.append((t3_usage_layout.MARKER, marker))

    cache_dir = root / "cache"
    if cache_dir.is_dir():
        for path in sorted(cache_dir.iterdir()):
            if path.is_file() and (
                SCAN_CACHE_RE.fullmatch(path.name) or path.name == "usage-model-rates.json"
            ):
                items.append((f"cache/{path.name}", path))
        deltas_dir = cache_dir / "deltas"
        if deltas_dir.is_dir():
            for path in sorted(deltas_dir.iterdir()):
                if path.is_file() and JSON_NAME_RE.fullmatch(path.name):
                    items.append((f"cache/deltas/{path.name}", path))

    conv_dir = root / "conversations"
    if conv_dir.is_dir():
        for path in sorted(conv_dir.iterdir()):
            if path.is_file() and not path.name.startswith(".") and SQLITE_NAME_RE.fullmatch(path.name) and path.stat().st_size > 0:
                items.append((f"conversations/{path.name}", path))

    oc_dir = root / "opencode"
    if oc_dir.is_dir():
        for path in sorted(oc_dir.iterdir()):
            if path.is_file() and OPENCODE_NAME_RE.fullmatch(path.name) and path.stat().st_size > 0:
                items.append((f"opencode/{path.name}", path))

    return items


class T3UsageStore:
    """Thread-safe host storage for `records-1` T3 usage artifacts under `<state_root>/t3-usage`."""

    def __init__(self, state_root: Path | str) -> None:
        self.state_root = Path(state_root)
        self.root = self.state_root / "t3-usage"
        self._lock = _lock_for(self.root)
        self._hash_cache: dict[str, tuple[int, int, str]] = {}

    def ensure_initialized(self) -> Path:
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            (self.root / "cache" / "deltas").mkdir(parents=True, exist_ok=True)
            (self.root / "conversations").mkdir(parents=True, exist_ok=True)
            (self.root / "opencode").mkdir(parents=True, exist_ok=True)
            marker = self.root / t3_usage_layout.MARKER
            desired = f"{t3_usage_layout.LAYOUT_NAME}\n"
            if not marker.is_file() or marker.read_text(encoding="utf-8", errors="ignore").strip() != t3_usage_layout.LAYOUT_NAME:
                _atomic_write_bytes(marker, desired.encode("utf-8"))
            return self.root

    def _sha256_for(self, rel_path: str, path: Path, st: os.stat_result) -> str:
        cached = self._hash_cache.get(rel_path)
        if cached and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
            return cached[2]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self._hash_cache[rel_path] = (st.st_size, st.st_mtime_ns, digest)
        return digest

    def manifest(self) -> dict[str, Any]:
        with self._lock:
            self.ensure_initialized()
            files: list[dict[str, Any]] = []
            total_bytes = 0
            for rel_path, path in _readable_files_under(self.root):
                st = path.stat()
                total_bytes += st.st_size
                files.append(
                    {
                        "path": rel_path,
                        "size": st.st_size,
                        "mtime_ns": st.st_mtime_ns,
                        "sha256": self._sha256_for(rel_path, path, st),
                    }
                )
            return {
                "layout": t3_usage_layout.LAYOUT_NAME,
                "total_bytes": total_bytes,
                "file_count": len(files),
                "files": files,
            }

    def read_rel_path(self, rel_path: str) -> tuple[bytes, str, int]:
        parts = _normalize_rel_path(rel_path)
        normalized = "/".join(parts)
        with self._lock:
            allowed = dict(_readable_files_under(self.root))
            if normalized not in allowed:
                if any(part.startswith("..") for part in parts):
                    raise PermissionError("Path traversal rejected")
                target = self.root / Path(*parts)
                if not target.exists():
                    raise FileNotFoundError(normalized)
                raise PermissionError(f"Path is not readable via usage API: {normalized}")
            path = allowed[normalized]
            st = path.stat()
            data = path.read_bytes()
            sha = self._sha256_for(normalized, path, st)
            return data, sha, st.st_mtime_ns

    def build_bundle_tar_gz(self, paths: list[str] | None = None) -> bytes:
        with self._lock:
            self.ensure_initialized()
            allowed = dict(_readable_files_under(self.root))
            selected = list(allowed)
            if paths:
                requested = {"/".join(_normalize_rel_path(item)) for item in paths}
                unknown = sorted(requested - set(allowed))
                if unknown:
                    raise PermissionError(f"Requested paths are not allowed: {unknown}")
                selected = [rel for rel in selected if rel in requested]

            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=1) as tar:
                for rel in selected:
                    data = allowed[rel].read_bytes()
                    st = allowed[rel].stat()
                    info = tarfile.TarInfo(name=rel)
                    info.size = len(data)
                    info.mtime = int(st.st_mtime)
                    info.mode = 0o644
                    tar.addfile(info, io.BytesIO(data))
            return buf.getvalue()

    def _classify_write(self, writer_id: str, parts: tuple[str, ...]) -> tuple[str, Path]:
        if parts == ("cache", "deltas", f"{writer_id}.json"):
            return "delta", self.root / "cache" / "deltas" / f"{writer_id}.json"
        if parts == ("cache", "usage-model-rates.json"):
            return "rates", self.root / "cache" / "usage-model-rates.json"
        if parts == ("opencode", f"opencode-{writer_id}.db"):
            return "opencode", self.root / "opencode" / f"opencode-{writer_id}.db"
        if (
            len(parts) == 2
            and parts[0] == "conversations"
            and not parts[1].startswith(".")
            and SQLITE_NAME_RE.fullmatch(parts[1])
        ):
            return "conversation", self.root / "conversations" / parts[1]
        raise PermissionError(
            f"Writer {writer_id!r} may not write path {'/'.join(parts)!r}"
        )

    def put_writer_file(
        self,
        writer_id: str,
        rel_path: str,
        data: bytes,
        *,
        mtime_ns: int | None = None,
        sha256: str | None = None,
    ) -> dict[str, Any]:
        clean_writer = validate_writer_id(writer_id)
        parts = _normalize_rel_path(rel_path)
        normalized = "/".join(parts)
        kind, dest = self._classify_write(clean_writer, parts)

        actual_sha = hashlib.sha256(data).hexdigest()
        if sha256 is not None and sha256.strip().lower() != actual_sha:
            raise ValueError("X-Sha256 digest mismatch")

        if kind in ("delta", "rates"):
            _validate_json_dict(data)
        elif kind == "opencode":
            _validate_sqlite_bytes(data)
        else:
            _validate_sqlite_bytes(data, allowed_tables=frozenset(t3_usage_slim.USED_TABLES))

        with self._lock:
            self.ensure_initialized()
            if dest.is_file():
                existing_st = dest.stat()
                existing_sha = self._sha256_for(normalized, dest, existing_st)
                if existing_sha == actual_sha:
                    return {
                        "path": normalized,
                        "sha256": actual_sha,
                        "size": existing_st.st_size,
                        "mtime_ns": existing_st.st_mtime_ns,
                        "updated": False,
                    }
                if kind in ("conversation", "rates") and mtime_ns is not None and mtime_ns < existing_st.st_mtime_ns:
                    return {
                        "path": normalized,
                        "sha256": existing_sha,
                        "size": existing_st.st_size,
                        "mtime_ns": existing_st.st_mtime_ns,
                        "updated": False,
                        "reason": "stale-mtime",
                    }
            stored_mtime_ns = _atomic_write_bytes(dest, data, mtime_ns=mtime_ns)
            self._hash_cache[normalized] = (len(data), stored_mtime_ns, actual_sha)
            return {
                "path": normalized,
                "sha256": actual_sha,
                "size": len(data),
                "mtime_ns": stored_mtime_ns,
                "updated": True,
            }

    def compact(self) -> dict[str, Any]:
        with self._lock:
            self.ensure_initialized()
            compacted = t3_usage_layout.compact(self.root / "cache")
            self._hash_cache.clear()
            version, _base, _ = t3_usage_layout._storage_version_and_base(self.root / "cache")
            return {"layout": t3_usage_layout.LAYOUT_NAME, "version": version, "compacted_deltas": compacted}

    def prune(self, days: int = 92) -> dict[str, Any]:
        if days < 1:
            raise ValueError("days must be >= 1")
        with self._lock:
            self.ensure_initialized()
            cutoff = time.time() - (days * 86400)
            removed = 0
            prune_dirs = getattr(t3_usage_slim, "_PRUNE_SUBDIRS", ("conversations", "opencode", "cache/deltas"))
            for rel_dir in prune_dirs:
                target_dir = self.root / rel_dir
                if not target_dir.is_dir():
                    continue
                for entry in list(target_dir.iterdir()):
                    if entry.is_file() and entry.stat().st_mtime < cutoff:
                        entry.unlink(missing_ok=True)
                        removed += 1
            self._hash_cache.clear()
            return {"removed": removed, "days": days}

    def status(self) -> dict[str, Any]:
        with self._lock:
            self.ensure_initialized()
            deltas, opencode_writers = t3_usage_layout.details(self.root)
            manifest = self.manifest()
            return {
                "root": str(self.root),
                "layout": t3_usage_layout.LAYOUT_NAME,
                "active": t3_usage_layout.active(self.root),
                "files": manifest["file_count"],
                "total_bytes": manifest["total_bytes"],
                "deltas": deltas,
                "opencode_writers": opencode_writers,
            }

    def backup_archive(self, dest_path: Path | str, passphrase: str | None = None) -> Path:
        dest = Path(dest_path)
        if passphrase is not None:
            check_passphrase(passphrase)
        with self._lock:
            if not self.root.is_dir():
                raise FileNotFoundError(f"T3 usage directory does not exist: {self.root}")
            payload = self.build_bundle_tar_gz()
        if passphrase is not None:
            payload = encrypt(payload, passphrase)
        _atomic_write_bytes(dest, payload, mode=0o600)
        return dest

    def restore_archive(self, src_path: Path | str, passphrase: str | None = None) -> Path:
        src = Path(src_path)
        raw = src.read_bytes()
        if looks_encrypted(raw):
            if passphrase is None:
                raise NotDecryptable("This T3 usage backup is encrypted; pass a passphrase.")
            raw = decrypt(raw, passphrase)
        elif passphrase is not None:
            raise NotDecryptable("This T3 usage backup is not encrypted.")

        self.state_root.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".t3-usage-restore-", dir=str(self.state_root)))
        previous = self.state_root / f".t3-usage-prev-{os.getpid()}-{time.time_ns()}"
        try:
            with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
                for member in tar.getmembers():
                    if member.isdir():
                        continue
                    if not member.isreg() or member.issym() or member.islnk():
                        raise ValueError(f"Unsupported archive entry type: {member.name!r}")
                    parts = _normalize_rel_path(member.name)
                    rel = "/".join(parts)
                    if not (
                        rel == t3_usage_layout.MARKER
                        or (len(parts) == 2 and parts[0] == "cache" and (SCAN_CACHE_RE.fullmatch(parts[1]) or parts[1] == "usage-model-rates.json"))
                        or (len(parts) == 3 and parts[:2] == ("cache", "deltas") and JSON_NAME_RE.fullmatch(parts[2]))
                        or (len(parts) == 2 and parts[0] == "conversations" and not parts[1].startswith(".") and SQLITE_NAME_RE.fullmatch(parts[1]))
                        or (len(parts) == 2 and parts[0] == "opencode" and OPENCODE_NAME_RE.fullmatch(parts[1]))
                    ):
                        raise ValueError(f"Unexpected path in usage backup: {rel!r}")
                    extracted = tar.extractfile(member)
                    if extracted is None:
                        raise ValueError(f"Missing payload for archive member: {rel!r}")
                    data = extracted.read()
                    if rel.endswith(".json"):
                        _validate_json_dict(data)
                    elif rel.endswith(".db"):
                        _validate_sqlite_bytes(
                            data,
                            allowed_tables=frozenset(t3_usage_slim.USED_TABLES)
                            if parts[0] == "conversations"
                            else None,
                        )
                    _atomic_write_bytes(
                        staging / Path(*parts),
                        data,
                        mtime_ns=int(member.mtime * 1_000_000_000) if member.mtime else None,
                    )

            with self._lock:
                self._ensure_stage_dirs(staging)
                if self.root.exists():
                    os.replace(self.root, previous)
                os.replace(staging, self.root)
                self._hash_cache.clear()
                shutil.rmtree(previous, ignore_errors=True)
                return self.root
        except Exception:
            if not self.root.exists() and previous.exists():
                os.replace(previous, self.root)
            shutil.rmtree(staging, ignore_errors=True)
            raise

    @staticmethod
    def _ensure_stage_dirs(stage: Path) -> None:
        (stage / "cache" / "deltas").mkdir(parents=True, exist_ok=True)
        (stage / "conversations").mkdir(parents=True, exist_ok=True)
        (stage / "opencode").mkdir(parents=True, exist_ok=True)
        marker = stage / t3_usage_layout.MARKER
        marker.write_text(f"{t3_usage_layout.LAYOUT_NAME}\n", encoding="utf-8")
