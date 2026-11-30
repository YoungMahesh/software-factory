"""Operator-only Codex login API, separate from the sandbox Bearer status endpoint."""

from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Response

from sandbox.profile_pool import Scope, mount_pool_routes
from sandbox.profile_pool._routes import pool_call


def _no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


login_router = APIRouter(prefix="/api/codex-admin", tags=["Codex Profiles"], dependencies=[Depends(_no_cache)])
_dispatch: Callable | None = None


def set_login_dispatcher(dispatch):
    global _dispatch
    _dispatch = dispatch


@login_router.post("/{label}/login", status_code=202)
def start_login(label: str, scope: Scope):
    if _dispatch is None:
        raise HTTPException(503, "Codex login worker is not configured")
    result = pool_call("codex", "Codex", lambda pool: pool.begin_login(scope, label))
    attempt = result["attempt"]
    if result["dispatch"]:
        try:
            _dispatch(scope.model_dump(), label, attempt["id"])
        except Exception:
            pool_call("codex", "Codex", lambda pool: pool.login(scope, label, attempt["id"]).fail())
            raise HTTPException(503, "Codex login worker could not be dispatched") from None
    return attempt


mount_pool_routes(login_router, "codex", "Codex")
