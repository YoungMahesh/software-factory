"""The Profile Pool's operator and CLI endpoints, identical for both providers: status, refresh, cancel, claims."""

from fastapi import APIRouter, HTTPException

from ._models import PoolView, SandboxProfilePreview, Scope


class SandboxClaim(Scope):
    name: str
    app: str
    expected_prefix: str
    expected: SandboxProfilePreview | None = None


class SandboxBind(Scope):
    label: str
    name: str
    app: str
    sandbox_id: str


class SandboxRelease(Scope):
    label: str
    name: str


def pool_call(provider: str, title: str, call, *, invalid=409):
    """Runs one pool transition; a refused transition is `invalid`, anything else is an outage that fails closed."""
    from sandbox.apps._store import get_default_store
    try:
        return call(get_default_store().profile_pool(provider))
    except ValueError as exc:
        raise HTTPException(invalid, str(exc)) from None
    except Exception:
        raise HTTPException(503, f"{title} profile service is unavailable; reservations have not been bypassed") from None


def mount_pool_routes(router: APIRouter, provider: str, title: str) -> None:
    def run(call, **options):
        return pool_call(provider, title, call, **options)

    @router.get("", response_model=PoolView)
    def profile_status(profile: str | None = None, testing: bool = False):
        return run(lambda pool: pool.status(Scope(profile=profile, testing=testing)), invalid=400)

    @router.post("/{label}/refresh")
    def refresh_owner(label: str, scope: Scope):
        return run(lambda pool: pool.refresh_claim(scope, label))

    @router.post("/{label}/login/{attempt_id}/cancel")
    def cancel_login(label: str, attempt_id: str, scope: Scope):
        return run(lambda pool: pool.login(scope, label, attempt_id).cancel())

    @router.post("/sandbox/reserve")
    def reserve_sandbox(payload: SandboxClaim):
        return run(lambda pool: pool.claim_for_sandbox(
            Scope(profile=payload.profile, testing=payload.testing),
            name=payload.name, app=payload.app, expected_prefix=payload.expected_prefix, expected=payload.expected))

    @router.post("/sandbox/bind")
    def bind_sandbox(payload: SandboxBind):
        return {"bound": run(lambda pool: pool.bind_sandbox(
            Scope(profile=payload.profile, testing=payload.testing),
            label=payload.label, name=payload.name, app=payload.app, sandbox_id=payload.sandbox_id))}

    @router.post("/sandbox/release")
    def release_sandbox(payload: SandboxRelease):
        return {"result": run(lambda pool: pool.release_failed_launch(
            Scope(profile=payload.profile, testing=payload.testing), label=payload.label, name=payload.name))}
