"""Basic-authenticated generic routes; a credential value is never serialized."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ._errors import Rejected, Unavailable
from ._service import HostConfig
from ._tools import read_tools_report
from ._validators import MAX_VALUE_LENGTH

_NO_STORE = {"Cache-Control": "no-store"}


def _no_cache(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api/host-config", tags=["Host Configuration"], dependencies=[Depends(_no_cache)])


def _fail(status: int, detail: str) -> HTTPException:
    return HTTPException(status, detail, headers=_NO_STORE)


def _call(action, *args):
    try:
        return getattr(HostConfig(), action)(*args)
    except KeyError:
        raise _fail(404, "Unknown host configuration key.") from None
    except Rejected as exc:
        raise _fail(422, str(exc)) from None
    except Unavailable as exc:
        raise _fail(503, str(exc) or "The service that verifies this value is temporarily unavailable.") from None
    except Exception:
        # Never echo the exception: it may carry a submitted value.
        raise _fail(503, "Host configuration is temporarily unavailable.") from None


class ValueBody(BaseModel):
    # Typed loosely so a validation error can never echo a submitted secret back.
    value: Any = None


@router.get("")
def list_values():
    return _call("view_all")


@router.get("/tools")
def tools_report():
    """Which provider CLIs the Local Factory found at startup; ``available`` is false on a Factory Host."""
    return read_tools_report()


@router.put("/{key}")
def save_value(key: str, body: ValueBody):
    if not isinstance(body.value, str):
        raise _fail(422, "Send the value as a string.")
    if len(body.value) > MAX_VALUE_LENGTH:
        raise _fail(422, f"The value must be at most {MAX_VALUE_LENGTH} characters.")
    return {"item": _call("save", key, body.value)}


@router.delete("/{key}")
def remove_value(key: str):
    removed = _call("remove", key)
    return {"removed": removed, "item": _call("view", key)}
