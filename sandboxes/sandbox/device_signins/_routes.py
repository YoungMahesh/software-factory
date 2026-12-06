"""Basic-authenticated Device Sign-in HTTP contract (ADR 0163)."""

from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr

from . import _service


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EnrollBody(_Body):
    environment_id: StrictStr


class LoginBody(_Body):
    instance_id: StrictStr
    replace: StrictBool = False


class CompleteBody(_Body):
    attempt_id: StrictStr
    callback_url: StrictStr


class CancelBody(_Body):
    attempt_id: StrictStr


class SignOutBody(_Body):
    instance_id: StrictStr
    confirmed: StrictBool


def create_router(store_getter: Callable | None = None, *, client_factory=None,
                  protocol_factory=None) -> APIRouter:
    """Dashboard auth is supplied by web.router; sandbox bearer credentials are rejected."""
    from sandbox.apps import get_default_store

    router = APIRouter(tags=["device-sign-ins"])
    get_store = store_getter or get_default_store

    def execute(request, fn, *args, **kwargs):
        if request.headers.get("authorization", "").lower().startswith("bearer "):
            raise HTTPException(status_code=403, detail="Device Sign-ins require dashboard authentication.")
        try:
            client = client_factory() if client_factory else None
            protocol = protocol_factory() if protocol_factory else None
            return fn(get_store(), *args, client=client, protocol=protocol, **kwargs)
        except _service.DeviceSignInError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from None

    @router.get("/api/device-sign-ins")
    def list_devices(request: Request):
        if request.headers.get("authorization", "").lower().startswith("bearer "):
            raise HTTPException(status_code=403, detail="Device Sign-ins require dashboard authentication.")
        return _service.list_devices(get_store())

    @router.get("/api/device-sign-ins/hosts")
    def hosts(request: Request):
        return execute(request, _service.discover)

    @router.post("/api/device-sign-ins", status_code=status.HTTP_201_CREATED)
    def enroll(body: EnrollBody, request: Request):
        return execute(request, _service.enroll, body.environment_id)

    @router.post("/api/device-sign-ins/{device_id}/refresh")
    def refresh(device_id: str, request: Request, body: _Body | None = None):
        return execute(request, _service.refresh, device_id)

    @router.post("/api/device-sign-ins/{device_id}/login")
    def login(device_id: str, body: LoginBody, request: Request):
        return execute(request, _service.login, device_id, body.instance_id, body.replace)

    @router.post("/api/device-sign-ins/{device_id}/complete")
    def complete(device_id: str, body: CompleteBody, request: Request):
        if not _valid_callback(body.callback_url):
            raise HTTPException(status_code=400, detail="Callback URL must be a valid loopback authorization callback.")
        return execute(request, _service.complete, device_id, body.attempt_id, body.callback_url)

    @router.post("/api/device-sign-ins/{device_id}/cancel")
    def cancel(device_id: str, body: CancelBody, request: Request):
        return execute(request, _service.cancel, device_id, body.attempt_id)

    @router.post("/api/device-sign-ins/{device_id}/sign-out")
    def sign_out(device_id: str, body: SignOutBody, request: Request):
        return execute(request, _service.sign_out, device_id, body.instance_id, body.confirmed)

    @router.delete("/api/device-sign-ins/{device_id}")
    def remove(device_id: str, request: Request):
        if request.headers.get("authorization", "").lower().startswith("bearer "):
            raise HTTPException(status_code=403, detail="Device Sign-ins require dashboard authentication.")
        try:
            return _service.remove(get_store(), device_id)
        except _service.DeviceSignInError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from None

    return router


def _valid_callback(value: str) -> bool:
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        query = parse_qs(parts.query, keep_blank_values=True, strict_parsing=True)
        return (len(value) <= 16384 and parts.scheme == "http" and host in {"127.0.0.1", "localhost", "::1"}
                and parts.port is not None and parts.port > 0 and parts.username is None and parts.password is None
                and not parts.fragment and parts.path == "/auth/callback"
                and len(query.get("code", [])) == 1 and bool(query["code"][0])
                and len(query.get("state", [])) == 1 and bool(query["state"][0]))
    except (ValueError, TypeError):
        return False
