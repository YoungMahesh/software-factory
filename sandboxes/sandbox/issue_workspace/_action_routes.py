"""HTTP boundary for explicit reviewed Close/Update Issue actions."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ._models import ActionOutcome


class ActionBody(BaseModel):
    """Only the two reviewed GitHub mutations and their exact payloads."""

    model_config = ConfigDict(extra="forbid")

    action: Literal["close", "update"]
    expected_version: str = Field(min_length=1, max_length=200)
    comment: str | None = Field(default=None, max_length=4000)
    title: str | None = Field(default=None, max_length=500)
    body: str | None = Field(default=None, max_length=20000)


def create_action_router(
    service_getter: Callable,
    *,
    authorized: Callable,
    invoke: Callable,
) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/api/issue-workspace/sessions/{session_id}/actions",
        response_model=ActionOutcome,
    )
    def apply_action(
        request: Request,
        response: Response,
        session_id: str,
        payload: ActionBody,
    ):
        authorized(request)
        outcome = invoke(
            lambda: service_getter().apply_action(
                session_id,
                payload.action,
                payload.expected_version,
                comment=payload.comment,
                title=payload.title,
                body=payload.body,
            )
        )
        response.headers["Cache-Control"] = "no-store"
        return outcome

    return router
