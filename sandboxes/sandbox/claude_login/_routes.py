"""Operator-only Claude PKCE login routes, separate from the sandbox Bearer status endpoint."""

from fastapi import APIRouter, Depends, HTTPException, Response

from sandbox.profile_pool import Scope, mount_pool_routes
from sandbox.profile_pool._routes import pool_call

from ._oauth import exchange_code, parse_submitted_code


def _no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


login_router = APIRouter(prefix="/api/claude-admin", tags=["Claude Profiles"], dependencies=[Depends(_no_cache)])


def _login(scope: Scope, label: str, attempt_id: str, step):
    return pool_call("claude", "Claude", lambda pool: step(pool.login(scope, label, attempt_id)))


@login_router.post("/{label}/login", status_code=202)
def start_login(label: str, scope: Scope):
    return pool_call("claude", "Claude", lambda pool: pool.begin_login(scope, label))["attempt"]


class Completion(Scope):
    code: str


@login_router.post("/{label}/login/{attempt_id}/complete")
def complete_login(label: str, attempt_id: str, body: Completion):
    scope = Scope(profile=body.profile, testing=body.testing)
    pkce = _login(scope, label, attempt_id, lambda hold: hold.pkce())
    try:
        code = parse_submitted_code(body.code, pkce["state"])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    claimed = _login(scope, label, attempt_id, lambda hold: hold.claim_complete())
    try:
        creds, config, meta = exchange_code(code, claimed["state"], claimed["verifier"])
    except ValueError:
        _login(scope, label, attempt_id, lambda hold: hold.fail())
        raise HTTPException(400, "Claude sign-in could not complete. Retry the login.") from None

    return _login(scope, label, attempt_id, lambda hold: hold.publish(creds, config, meta.get("account")))


mount_pool_routes(login_router, "claude", "Claude")
