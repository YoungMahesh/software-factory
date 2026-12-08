"""Basic-authenticated Context7 Connect routes; the device code and API key are never serialized."""

from fastapi import APIRouter, Depends, HTTPException, Response

from sandbox.host_config import Rejected
from sandbox.host_config import Unavailable as HostUnavailable

from . import _client
from ._service import Context7LoginService

_NO_STORE = {"Cache-Control": "no-store"}


def _no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/context7-login", tags=["Context7 Connect"], dependencies=[Depends(_no_cache)])


def _fail(status: int, detail: str) -> HTTPException:
    return HTTPException(status, detail, headers=_NO_STORE)


def _call(action):
    try:
        return getattr(Context7LoginService(), action)()
    except KeyError:
        raise _fail(404, "No Context7 sign-in is in progress.") from None
    except _client.Expired:
        raise _fail(410, "The Context7 sign-in expired. Start again.") from None
    except _client.Denied as exc:
        raise _fail(403, str(exc)) from None
    except Rejected as exc:
        raise _fail(422, str(exc)) from None
    except (_client.Unavailable, HostUnavailable):
        raise _fail(503, "Context7 is temporarily unavailable. Try again.") from None
    except Exception:
        raise _fail(503, "Context7 Connect is temporarily unavailable.") from None


@router.get("")
def status():
    return _call("view")


@router.post("")
def start():
    return _call("start")


@router.post("/poll")
def poll():
    return _call("poll")


@router.delete("")
def cancel():
    return _call("cancel")
