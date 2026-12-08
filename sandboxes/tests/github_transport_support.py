"""One scripted GitHub transport for the shared seam and the clients that adopt it."""

from __future__ import annotations

from collections import deque
import json
from typing import Callable
from unittest.mock import patch

from sandbox.github import (
    GitHubError,
    GitHubRequest,
    GitHubResponse,
    GitHubTransportError,
)


def route_config_store(transport):
    """Point the Central Config Store's production adapter at one scripted transport."""

    def build(token, **kwargs):
        from sandbox.github import GitHubClient

        return GitHubClient(token, transport=transport, **kwargs)

    return patch("sandbox.config_store.GitHubClient", side_effect=build)


def json_response(
    payload,
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
    url: str = "https://api.github.com/test",
) -> GitHubResponse:
    return GitHubResponse(
        status=status,
        headers={key.lower(): value for key, value in (headers or {}).items()},
        body=json.dumps(payload).encode("utf-8"),
        url=url,
    )


def empty_response(
    status: int = 204, headers: dict[str, str] | None = None
) -> GitHubResponse:
    return GitHubResponse(
        status=status,
        headers={key.lower(): value for key, value in (headers or {}).items()},
        body=b"",
        url="https://api.github.com/test",
    )


def redirect_response(location: str, *, status: int = 302) -> GitHubResponse:
    return empty_response(status, {"Location": location})


def body_response(body: bytes, *, status: int = 200) -> GitHubResponse:
    return GitHubResponse(
        status=status, headers={}, body=body, url="https://api.github.com/download"
    )


class ScriptedTransport:
    """Replays queued GitHub responses and records every request it was asked to send."""

    def __init__(
        self,
        *responses: GitHubResponse | Exception,
        handler: Callable[[GitHubRequest], GitHubResponse] | None = None,
    ):
        self.responses = deque(responses)
        self.handler = handler
        self.requests: list[GitHubRequest] = []

    def send(self, request: GitHubRequest) -> GitHubResponse:
        self.requests.append(request)
        if self.handler is not None:
            return self.handler(request)
        if not self.responses:
            raise AssertionError(
                f"Unexpected GitHub request: {request.method} {request.url}"
            )
        response = self.responses.popleft()
        if isinstance(response, GitHubError):
            raise response
        if isinstance(response, Exception):
            raise GitHubTransportError(type(response).__name__) from None
        return response
