"""The Settings Export file: its envelope, its schema version, and reading an older or newer file."""

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from ._plan import InvalidFile

SCHEMA_VERSION = 1
KIND = "software-factory-settings-export"
MAX_DOCUMENT_BYTES = 1_000_000

# MIGRATIONS[n] turns a version-n document into a version n+1 one. Version 1 is the first, so none exist yet.
MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def build(sections: dict[str, dict]) -> dict:
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    return {"kind": KIND, "schema_version": SCHEMA_VERSION, "exported_at": stamp, "sections": sections}


def read(document: Any) -> dict[str, Any]:
    """The document migrated to this backend's schema version; refuses a newer file and anything that is not an export."""
    if not isinstance(document, dict) or document.get("kind") != KIND:
        raise InvalidFile("This is not a Settings Export file.")
    version = document.get("schema_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise InvalidFile("The file has no valid schema_version.")
    if version > SCHEMA_VERSION:
        raise InvalidFile(
            f"This file uses schema version {version}, but this Factory understands up to version {SCHEMA_VERSION}. "
            "Update this Factory, then import again."
        )
    while version < SCHEMA_VERSION:
        migrate = MIGRATIONS.get(version)
        if migrate is None:
            raise InvalidFile(f"Schema version {version} can no longer be imported.")
        document = migrate(document)
        version += 1
    sections = document.get("sections")
    if not isinstance(sections, dict):
        raise InvalidFile("The file has no sections.")
    return sections
