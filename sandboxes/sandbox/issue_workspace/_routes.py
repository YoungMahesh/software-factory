"""HTTP boundary for the authenticated Issue workspace."""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, HTTPException, Query, Request, Response

from ._models import (
    IssueAccessDenied,
    IssueDetail,
    IssueNotFound,
    IssueUnavailable,
)


def create_router(
    service_getter: Callable, *, management_permission: Callable | None
) -> APIRouter:
    router = APIRouter()

    @router.get("/api/issue-workspace/issue", response_model=IssueDetail)
    def get_issue(
        request: Request,
        response: Response,
        repo: str = Query(min_length=1, max_length=200),
        number: int = Query(ge=1),
    ):
        if management_permission is None:
            raise HTTPException(403, "Dashboard authentication required")
        if management_permission(request) is False:
            raise HTTPException(403, "Dashboard authentication required")
        try:
            detail = service_getter().issue(repo, number)
        except IssueAccessDenied as error:
            raise HTTPException(403, str(error)) from None
        except IssueNotFound as error:
            raise HTTPException(404, str(error)) from None
        except IssueUnavailable as error:
            raise HTTPException(502, str(error)) from None
        except ValueError as error:
            raise HTTPException(400, str(error)) from None
        except RuntimeError as error:
            raise HTTPException(502, str(error)) from None
        response.headers["Cache-Control"] = "no-store"
        return detail

    return router
