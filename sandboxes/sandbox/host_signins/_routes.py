"""Dashboard router factory for Factory Host Codex and Claude sign-ins."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ._flows import LoginFlows
from ._service import HostSignIns


class CreateBody(BaseModel):
    provider: str
    name: str


class CodeBody(BaseModel):
    code: str


def create_router(store_or_getter, *, codex_rpc=None, claude_start=None, claude_exchange=None):
    get_store = store_or_getter if callable(store_or_getter) else (lambda: store_or_getter)
    flow_options = {}
    if codex_rpc is not None: flow_options["codex_rpc"] = codex_rpc
    if claude_start is not None: flow_options["claude_start"] = claude_start
    if claude_exchange is not None: flow_options["claude_exchange"] = claude_exchange

    def service() -> HostSignIns:
        return HostSignIns(get_store())

    def flows() -> LoginFlows:
        return LoginFlows(get_store(), **flow_options)

    router = APIRouter(prefix="/api/host-sign-ins", tags=["Factory Host Sign-ins"])

    @router.get("")
    def list_sign_ins():
        return {"sign_ins": service().list()}

    @router.post("", status_code=201)
    def create(body: CreateBody):
        try: return service().create(body.provider, body.name)
        except ValueError as exc: raise HTTPException(400, str(exc)) from None

    @router.post("/{sign_in_id}/login", status_code=202)
    def login(sign_in_id: str):
        try: return flows().start(sign_in_id)
        except KeyError: raise HTTPException(404, "Sign-in not found") from None
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from None

    @router.get("/{sign_in_id}/login")
    def poll(sign_in_id: str):
        row = service().get(sign_in_id)
        if not row: raise HTTPException(404, "Sign-in not found")
        return {"attempt": row["attempt"]}

    @router.post("/{sign_in_id}/login/code")
    def complete(sign_in_id: str, body: CodeBody):
        try: return {"attempt": flows().complete_claude(sign_in_id, body.code)}
        except KeyError: raise HTTPException(404, "Sign-in not found") from None
        except ValueError as exc: raise HTTPException(400, str(exc)) from None
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from None

    @router.delete("/{sign_in_id}/login")
    def cancel(sign_in_id: str):
        if not service().get(sign_in_id): raise HTTPException(404, "Sign-in not found")
        return {"attempt": flows().cancel(sign_in_id)}

    @router.delete("/{sign_in_id}")
    def remove(sign_in_id: str):
        try: removed = service().remove(sign_in_id)
        except RuntimeError as exc: raise HTTPException(409, str(exc)) from None
        if not removed: raise HTTPException(404, "Sign-in not found")
        return {"removed": True}

    return router
