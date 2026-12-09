"""Low-level Project Record API and the one-time Central Config Store import."""

from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from sandbox.apps._store import get_default_store
from sandbox.config_store import (
    CentralConfigStore,
    ConfigStoreError,
    ConfigStoreHTTPError,
)
from sandbox.decisions import DecisionStore, parse_decision
from sandbox.env_store import resolve_gh_org, resolve_gh_token
from sandbox.projects._record_store import default_project_record_store

router = APIRouter(tags=["projects"])


class RecordWritePayload(BaseModel):
    content: str
    expected_sha: str | None = None


class RecordDeletePayload(BaseModel):
    expected_sha: str


def _store():
    return default_project_record_store()


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, ConfigStoreHTTPError):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Project record changed."
        )
    if isinstance(exc, ConfigStoreError):
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Project record store request failed ({type(exc).__name__}).",
        )
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/api/project-records")
def list_records(directory: str = Query(...)) -> dict:
    try:
        return {"entries": _store().list_directory(directory)}
    except Exception as exc:  # noqa: BLE001 - map every store failure to one API error
        raise _error(exc) from None


@router.get("/api/project-records/tree")
def list_record_tree() -> dict:
    try:
        return {"entries": _store().list_tree()}
    except Exception as exc:  # noqa: BLE001 - map every store failure to one API error
        raise _error(exc) from None


@router.get("/api/project-records/{path:path}")
def read_record(path: str) -> dict:
    try:
        stored = _store().read(path)
    except Exception as exc:  # noqa: BLE001 - map every store failure to one API error
        raise _error(exc) from None
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project record was not found.",
        )
    return {
        "path": stored.path,
        "sha": stored.sha,
        "content": base64.b64encode(stored.content).decode("ascii"),
    }


@router.put("/api/project-records/{path:path}", status_code=status.HTTP_200_OK)
def write_record(path: str, payload: RecordWritePayload) -> dict:
    try:
        content = base64.b64decode(payload.content.encode("ascii"), validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Record content is not valid base64.",
        ) from None
    try:
        stored = _store().write(
            path, content, "Write Project record", expected_sha=payload.expected_sha
        )
    except Exception as exc:  # noqa: BLE001 - map every store failure to one API error
        raise _error(exc) from None
    return {"path": stored.path, "sha": stored.sha, "size": stored.size}


@router.delete(
    "/api/project-records/{path:path}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_record(path: str, payload: RecordDeletePayload) -> None:
    try:
        _store().delete(path, payload.expected_sha, "Delete Project record")
    except Exception as exc:  # noqa: BLE001 - map every store failure to one API error
        raise _error(exc) from None


@router.post("/api/project-records/import")
def import_records() -> dict:
    owner, token = resolve_gh_org(), resolve_gh_token()
    if not owner or not token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The Central Config Store is not configured.",
        )
    config = CentralConfigStore(owner, token)
    try:
        report = _store().import_from(config)
        decisions = DecisionStore(get_default_store().database)
        imported = report.imported
        skipped = report.skipped
        conflicts = list(report.conflicts)
        for entry in config.list_directory("decisions"):
            name = str(entry.get("name") or "")
            if entry.get("type", "file") != "file" or not name.endswith(".yml"):
                continue
            stored = config.read(f"decisions/{name}")
            if stored is None:
                continue
            try:
                if decisions.import_record(parse_decision(stored.content)):
                    imported += 1
                else:
                    skipped += 1
            except Exception:  # noqa: BLE001 - report the conflicting record without stopping the import
                conflicts.append(f"decisions/{name}")
    except Exception as exc:  # noqa: BLE001 - map every store failure to one API error
        raise _error(exc) from None
    return {"imported": imported, "skipped": skipped, "conflicts": conflicts}
