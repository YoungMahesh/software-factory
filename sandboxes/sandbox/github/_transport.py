"""The injected GitHub transport: one request shape, bounded reads, and no redirects by default."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Mapping, Protocol

import httpx

DEFAULT_TIMEOUT_SECONDS = 20.0


@dataclass(frozen=True)
class GitHubRequest:
    """Everything a transport needs to perform one GitHub request."""

    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes | None = None
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    max_bytes: int | None = None


@dataclass(frozen=True)
class GitHubResponse:
    """An HTTP answer and its raw body, with headers normalized to lower case."""

    status: int
    headers: Mapping[str, str]
    body: bytes
    url: str = ""

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.body.decode("utf-8")) if self.body else {}

    def json_or_text(self) -> dict:
        """The body when it is a JSON object, otherwise GitHub's message-shaped fallback."""
        try:
            value = self.json()
        except (ValueError, UnicodeDecodeError):
            return {"message": self.text()[:500]}
        return value if isinstance(value, dict) else {"message": str(value)}


class Transport(Protocol):
    """The sole external seam. Tests supply a scripted implementation of this protocol."""

    def send(self, request: GitHubRequest) -> GitHubResponse: ...


class HttpxTransport:
    """The production adapter. An injected httpx transport serves automation and Issue tests."""

    def __init__(self, transport: httpx.BaseTransport | None = None):
        self._transport = transport

    def send(self, request: GitHubRequest) -> GitHubResponse:
        try:
            with httpx.Client(
                transport=self._transport,
                timeout=request.timeout,
                follow_redirects=False,
            ) as client:
                outgoing = client.build_request(
                    request.method,
                    request.url,
                    headers=dict(request.headers),
                    content=request.body,
                )
                response = client.send(outgoing, stream=request.max_bytes is not None)
                try:
                    body = _read_body(response, request.max_bytes)
                finally:
                    response.close()
                return GitHubResponse(
                    status=response.status_code,
                    headers={
                        key.lower(): value for key, value in response.headers.items()
                    },
                    body=body,
                    url=str(response.url),
                )
        except httpx.HTTPError as exc:
            from ._errors import GitHubTransportError

            raise GitHubTransportError(type(exc).__name__) from None


def _read_body(response: httpx.Response, max_bytes: int | None) -> bytes:
    if max_bytes is None:
        return response.read()
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_bytes():
        chunks.append(chunk)
        total += len(chunk)
        if total > max_bytes:
            break
    return b"".join(chunks)
