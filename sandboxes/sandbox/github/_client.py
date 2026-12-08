"""The small GitHub interface: request, paged, graphql and download over an injected transport."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import json as jsonlib
from typing import Any
import urllib.parse

from ._errors import GitHubError
from ._links import next_link
from ._transport import (
    DEFAULT_TIMEOUT_SECONDS,
    GitHubRequest,
    GitHubResponse,
    HttpxTransport,
    Transport,
)

DEFAULT_API_URL = "https://api.github.com"
DEFAULT_API_VERSION = "2022-11-28"
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 5


class GitHubClient:
    """GitHub access with one policy for auth, redirects, pagination and failures.

    The token is supplied by the caller; this module never reads the environment.
    ``accept`` and ``extra_headers`` let a domain keep its documented headers while
    the shared defaults stay the same.
    """

    def __init__(
        self,
        token: str | None,
        *,
        base_url: str = DEFAULT_API_URL,
        transport: Transport | None = None,
        user_agent: str = "software-factory-github",
        api_version: str | None = DEFAULT_API_VERSION,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        accept: str = "application/vnd.github+json",
        extra_headers: Mapping[str, str] | None = None,
    ):
        self.token = token.strip() if token else None
        self.base_url = base_url.rstrip("/")
        self.transport = transport or HttpxTransport()
        self.user_agent = user_agent
        self.api_version = api_version
        self.timeout = timeout
        self.accept = accept
        self.extra_headers = dict(extra_headers or {})

    def url(self, path_or_url: str, params: Mapping[str, Any] | None = None) -> str:
        url = (
            path_or_url
            if path_or_url.startswith(("http://", "https://"))
            else self.base_url
            + (path_or_url if path_or_url.startswith("/") else "/" + path_or_url)
        )
        query = urllib.parse.urlencode(
            {key: value for key, value in (params or {}).items() if value is not None},
            doseq=True,
        )
        if not query:
            return url
        return url + ("&" if "?" in url else "?") + query

    def send(
        self,
        method: str,
        path_or_url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Mapping[str, Any] | None = None,
        data: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float | None = None,
        max_bytes: int | None = None,
    ) -> GitHubResponse:
        body = data
        request_headers = self._headers()
        if json is not None:
            body = jsonlib.dumps(json).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        request_headers.update(headers or {})
        request = GitHubRequest(
            method=method,
            url=self.url(path_or_url, params),
            headers=request_headers,
            body=body,
            timeout=self.timeout if timeout is None else timeout,
            max_bytes=max_bytes,
        )
        return self.transport.send(request)

    def request(
        self,
        method: str,
        path_or_url: str,
        *,
        accepted: tuple[int, ...] = (200,),
        **kwargs,
    ) -> GitHubResponse:
        response = self.send(method, path_or_url, **kwargs)
        if response.status not in accepted:
            raise GitHubError(
                f"GitHub request failed with HTTP {response.status}",
                status=response.status,
                response=response,
            )
        return response

    def paged(
        self,
        path_or_url: str,
        *,
        params: Mapping[str, Any] | None = None,
        max_pages: int = 10,
        accepted: tuple[int, ...] = (200,),
    ) -> Iterator[GitHubResponse]:
        """Yield at most ``max_pages`` responses, following GitHub's Link rel=next."""
        url, query = path_or_url, params
        for _ in range(max_pages):
            if not url:
                return
            response = self.request("GET", url, params=query, accepted=accepted)
            yield response
            url, query = next_link(response.headers), None

    def graphql(self, query: str, variables: Mapping[str, Any] | None = None):
        response = self.request(
            "POST",
            "/graphql",
            json={"query": query, "variables": dict(variables or {})},
        )
        return response.json()

    def download(
        self,
        path_or_url: str,
        *,
        max_bytes: int,
        timeout: float | None = None,
    ) -> bytes:
        """Download a GitHub asset; the token is sent to the API URL only, never a redirect target."""
        url = self.url(path_or_url)
        response = self.transport.send(
            GitHubRequest(
                method="GET",
                url=url,
                headers=self._headers(),
                timeout=self.timeout if timeout is None else timeout,
                max_bytes=max_bytes,
            )
        )
        redirects = 0
        while response.status in REDIRECT_STATUSES and redirects < _MAX_REDIRECTS:
            location = response.headers.get("location")
            if not location:
                break
            redirects += 1
            url = urllib.parse.urljoin(response.url or url, location)
            # Deliberately anonymous: a redirect target must never receive the token.
            response = self.transport.send(
                GitHubRequest(
                    method="GET",
                    url=url,
                    headers={"Accept": self.accept, "User-Agent": self.user_agent},
                    timeout=self.timeout if timeout is None else timeout,
                    max_bytes=max_bytes,
                )
            )
        if response.status != 200:
            raise GitHubError(
                f"GitHub request failed with HTTP {response.status}",
                status=response.status,
                response=response,
            )
        if len(response.body) > max_bytes:
            raise GitHubError(
                "GitHub response was larger than the allowed download size",
                status=response.status,
                response=response,
                kind="too_large",
            )
        return response.body

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": self.accept, "User-Agent": self.user_agent}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.api_version:
            headers["X-GitHub-Api-Version"] = self.api_version
        headers.update(self.extra_headers)
        return headers
