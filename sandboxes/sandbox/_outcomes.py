"""Runs sandbox launches and snapshot captures and turns every failure into an HTTP error.

Private module beside the route modules (`web.py`, `_host_routes.py`). Its
interface is two functions that either return the response model or raise
`fastapi.HTTPException`, so each route stays a thin adapter and one failure class
maps to one status code and one `detail` on every surface (ADR 0118).

Dependencies are resolved at call time through their defining modules
(`launcher.launch_sandbox`, `snapshots.capture_sandbox_snapshot`,
`profiles.get_client_for_profile`). Tests patch those definition sites; this
module must never hold a from-import reference to them.
"""

from __future__ import annotations

import logging
from typing import Callable

from fastapi import HTTPException, status
import modal

from sandbox import launcher, profiles, snapshots
from sandbox.config import DEFAULT_SNAPSHOT_TIMEOUT
from sandbox.core import LaunchRequest, LaunchResponse, SnapshotResponse
from sandbox.profile_pool import ProfilePreviewChanged

logger = logging.getLogger(__name__)

# The launcher signals missing Factory Host credential files with a plain
# FileNotFoundError, so the message text is the only discriminator (ADR 0118).
_CREDENTIAL_MARKERS = ("credentials", "github-orgs", "gh_token")


def launch(
    req: LaunchRequest,
    *,
    profile: str | None = None,
    log_cb: Callable[[str], None] | None = None,
    origin: str = "sandboxes",
) -> LaunchResponse:
    """Launches a sandbox, records its Sandbox Features, and returns its connection metadata.

    `origin` names the surface that launched it (`sandboxes`, `snapshot` or `cli`).
    A failure to record never fails a launch that already created the sandbox (ADR 0121).

    When `profile` names a Modal Profile, its client is resolved first and the
    sandbox is created under it; without one the launcher resolves any
    `req.profile` itself. Raises HTTPException with status 400 for an invalid
    profile or launch options, 404 for a missing file, 409 for an existing
    sandbox, or 500 for missing Factory Backend credentials and other failures.
    """
    client = _resolve_client(profile)
    try:
        _, response = launcher.launch_sandbox(req, client=client, log_cb=log_cb)
    except Exception as exc:
        raise _launch_failure(exc) from exc
    _record_features(req, response, profile=profile, origin=origin)
    return response


def capture_snapshot(
    sandbox_id: str,
    *,
    ttl_days: int = 30,
    terminate: bool = False,
    name: str = "",
    profile: str | None = None,
    timeout: int = DEFAULT_SNAPSHOT_TIMEOUT,
) -> SnapshotResponse:
    """Captures a filesystem snapshot of a running sandbox and records it.

    Without a `profile`, capture discovers the Modal Profile that owns the
    sandbox. Raises HTTPException with status 500 for any capture failure.
    """
    try:
        result = snapshots.capture_sandbox_snapshot(
            sandbox_id=sandbox_id,
            ttl_days=ttl_days,
            terminate=terminate,
            name=name,
            profile=profile,
            timeout=timeout,
            echo=False,
        )
        return result.to_response()
    except Exception as exc:
        logger.error("Failed to capture snapshot for %s: %s", sandbox_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Snapshot capture failed: {exc}",
        ) from exc


def _record_features(req: LaunchRequest, response: LaunchResponse, *, profile: str | None, origin: str) -> None:
    try:
        from sandbox.apps._features import features_from_launch
        from sandbox.apps._store import get_default_store

        get_default_store().record_sandbox_features(features_from_launch(req, response, origin=origin, profile=profile))
    except Exception:
        logger.exception("Could not record Sandbox Features for %s; it will not be offered in the Builder", response.sandbox_id)


def _resolve_client(profile: str | None) -> modal.Client | None:
    if not profile:
        return None
    try:
        return profiles.get_client_for_profile(profile)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid profile '{profile}': {exc}",
        ) from exc


def _launch_failure(exc: Exception) -> HTTPException:
    if isinstance(exc, ProfilePreviewChanged):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, FileNotFoundError):
        message = str(exc)
        if any(marker in message.lower() for marker in _CREDENTIAL_MARKERS):
            logger.error("Factory Backend missing credentials: %s", message)
            return HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Factory Backend missing credentials: {message}. Ensure GH_TOKEN is present in .env and redeploy.",
            )
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=message)
    if isinstance(exc, modal.exception.AlreadyExistsError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Sandbox already exists: {exc}")
    logger.error("Failed to launch sandbox: %s", exc)
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=f"Failed to launch sandbox: {exc}",
    )
