"""Host-owned Factory Project records in `factory.db` (ADR 0179).

Project Feature Manifests, Comparison Reports, and Pending Decisions used to be files in the Central
Config Store. This module keeps the same file paths and compare-and-swap contract over one SQLite
table, so the existing manifest, comparison, and decision stores keep their schemas and behavior while
the Factory Host becomes the single source of truth.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from sandbox.config_store import ConfigStoreHTTPError, StoredCommit, StoredFile
from sandbox.factory_db import FactoryDatabase

if TYPE_CHECKING:
    from sandbox.config_store import CentralConfigStore

_PROJECT_RECORDS_SCHEMA = """
CREATE TABLE IF NOT EXISTS factory_project_records (
    path TEXT PRIMARY KEY,
    content BLOB NOT NULL,
    sha TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""
_ALLOWED_ROOTS = ("projects", "decisions")
_PROJECT_FILES = ("features.yml", "comparison.yml")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _validated(path: str, *, allow_root: bool = False) -> str:
    if not path or path.startswith("/") or "\\" in path or "\0" in path:
        raise ValueError(f"Invalid Factory Project record path: {path!r}")
    parts = PurePosixPath(path).parts
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Invalid Factory Project record path: {path!r}")
    if not parts or parts[0] not in _ALLOWED_ROOTS:
        raise ValueError(
            "Factory Project records are limited to projects/ and decisions/."
        )
    if len(parts) == 1 and not allow_root:
        raise ValueError("A record path must name a file.")
    return "/".join(parts)


@dataclass(frozen=True)
class ImportReport:
    imported: int = 0
    skipped: int = 0
    conflicts: tuple[str, ...] = ()


class ProjectRecordStore:
    """The `factory.db` file store for project records, with the Central Config Store's write contract."""

    def __init__(self, database: FactoryDatabase | str | os.PathLike[str]):
        self.database = FactoryDatabase.coerce(database)
        self.database.register_schema(
            "factory_project_records", _PROJECT_RECORDS_SCHEMA
        )

    def read(self, path: str) -> StoredFile | None:
        clean = _validated(path)
        with self.database.read() as conn:
            row = conn.execute(
                "SELECT content, sha FROM factory_project_records WHERE path = ?",
                (clean,),
            ).fetchone()
        if row is None:
            return None
        return StoredFile(clean, bytes(row["content"]), str(row["sha"]))

    def write(
        self,
        path: str,
        content: bytes,
        message: str,
        *,
        expected_sha: str | None = None,
    ) -> StoredCommit:
        del message
        clean = _validated(path)
        sha = hashlib.sha256(content).hexdigest()
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT sha FROM factory_project_records WHERE path = ?", (clean,)
            ).fetchone()
            current = str(row["sha"]) if row is not None else None
            if expected_sha is None and current is not None:
                raise ConfigStoreHTTPError(
                    409, {"message": "Project record already exists."}, clean
                )
            if expected_sha is not None and current != expected_sha:
                raise ConfigStoreHTTPError(
                    409, {"message": "Project record changed."}, clean
                )
            conn.execute(
                """
                INSERT INTO factory_project_records (path, content, sha, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    content = excluded.content,
                    sha = excluded.sha,
                    updated_at = excluded.updated_at
                """,
                (clean, content, sha, _now()),
            )
        return StoredCommit(clean, sha, sha, size=len(content))

    def delete(self, path: str, expected_sha: str, message: str) -> None:
        del message
        clean = _validated(path)
        if not expected_sha:
            raise ValueError("Deleting a Project record requires its expected sha.")
        with self.database.transaction() as conn:
            row = conn.execute(
                "SELECT sha FROM factory_project_records WHERE path = ?", (clean,)
            ).fetchone()
            if row is None or str(row["sha"]) != expected_sha:
                raise ConfigStoreHTTPError(
                    409, {"message": "Project record changed."}, clean
                )
            conn.execute("DELETE FROM factory_project_records WHERE path = ?", (clean,))

    def list_directory(self, path: str) -> list[dict]:
        clean = _validated(path, allow_root=True)
        with self.database.read() as conn:
            rows = conn.execute(
                "SELECT path FROM factory_project_records WHERE path LIKE ? ORDER BY path",
                (f"{clean}/%",),
            ).fetchall()
        entries: dict[str, dict] = {}
        prefix = f"{clean}/"
        for row in rows:
            rest = str(row["path"])[len(prefix) :]
            name, _, tail = rest.partition("/")
            if not name or name in entries:
                continue
            entries[name] = {"name": name, "type": "dir" if tail else "file"}
        return list(entries.values())

    def list_tree(self) -> list[dict]:
        with self.database.read() as conn:
            rows = conn.execute(
                "SELECT path, sha, length(content) AS size FROM factory_project_records ORDER BY path"
            ).fetchall()
        return [
            {
                "path": str(row["path"]),
                "type": "blob",
                "sha": str(row["sha"]),
                "size": int(row["size"] or 0),
            }
            for row in rows
        ]

    def import_from(self, config: CentralConfigStore) -> ImportReport:
        """Copy the old config-store records once, never overwriting a host record that differs."""
        paths: list[str] = []
        for entry in config.list_directory("projects"):
            if entry.get("type") != "dir" or not entry.get("name"):
                continue
            repo = str(entry["name"])
            paths.extend(f"projects/{repo}/{name}" for name in _PROJECT_FILES)
        for entry in config.list_directory("decisions"):
            name = str(entry.get("name") or "")
            if entry.get("type", "file") == "file" and name.endswith(".yml"):
                paths.append(f"decisions/{name}")

        imported = skipped = 0
        conflicts: list[str] = []
        for path in paths:
            stored = config.read(path)
            if stored is None:
                continue
            current = self.read(path)
            if current is None:
                self.write(path, stored.content, f"Import {path}")
                imported += 1
            elif current.content == stored.content:
                skipped += 1
            else:
                conflicts.append(path)
        return ImportReport(
            imported=imported, skipped=skipped, conflicts=tuple(conflicts)
        )

    def paths(self) -> Iterable[str]:
        with self.database.read() as conn:
            rows = conn.execute(
                "SELECT path FROM factory_project_records ORDER BY path"
            ).fetchall()
        return (str(row["path"]) for row in rows)


def default_project_record_store() -> ProjectRecordStore:
    """The process-wide Project Store on the same `factory.db` as the Factory Backend."""
    from sandbox.apps._store import get_default_store

    return ProjectRecordStore(get_default_store().database)


__all__ = ["ImportReport", "ProjectRecordStore", "default_project_record_store"]
