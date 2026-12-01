"""Basic-authenticated dashboard management; the API key is never serialized."""

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ._models import NO_SUBSCRIPTION, REJECTED
from ._service import InvalidKey, SignInService
from ._usage import KeyRejected, SubscriptionRequired, Unavailable

_NO_STORE = {"Cache-Control": "no-store"}


def _no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/opencode-admin", tags=["OpenCode Sign-in"], dependencies=[Depends(_no_cache)])


def _fail(status: int, detail: str) -> HTTPException:
    return HTTPException(status, detail, headers=_NO_STORE)


def _call(action, *args):
    try:
        return getattr(SignInService(), action)(*args)
    except InvalidKey as exc:
        raise _fail(422, str(exc)) from None
    except KeyRejected:
        raise _fail(422, REJECTED) from None
    except SubscriptionRequired:
        raise _fail(409, NO_SUBSCRIPTION) from None
    except Unavailable:
        raise _fail(503, "OpenCode is temporarily unavailable. Try again later.") from None
    except KeyError:
        raise _fail(404, "No OpenCode sign-in is saved.") from None
    except Exception:
        raise _fail(503, "The OpenCode sign-in service is temporarily unavailable.") from None


class KeyBody(BaseModel):
    key: str = ""


@router.get("")
def status():
    return _call("view")


@router.put("")
def save(body: KeyBody):
    return _call("set_key", body.key)


@router.post("/check")
def check():
    return _call("check")


@router.delete("")
def remove():
    return {"removed": _call("remove")}
