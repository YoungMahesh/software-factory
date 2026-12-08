"""The one GitHub failure classification: an HTTP status, a response, and whether it is definite."""

from __future__ import annotations

# A definitive answer says GitHub refused or rejected the request, so the caller may
# retry a different request. Anything else (a timeout, a redirect, a 5xx) is ambiguous.
DEFINITIVE_STATUSES = frozenset({400, 401, 403, 404, 410, 422, 429})


class GitHubError(RuntimeError):
    """A GitHub request that did not succeed.

    The message is fixed by the caller and never contains a response body or the text
    of a transport exception, both of which can carry credentials.
    """

    def __init__(
        self,
        message: str = "GitHub request failed",
        *,
        status: int | None = None,
        response=None,
        kind: str | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.response = response
        self.kind = kind

    @property
    def status_code(self) -> int | None:
        """The httpx-era spelling some callers already use."""
        return self.status

    @property
    def definitive(self) -> bool:
        """True only for an HTTP answer that settles whether the request took effect."""
        return self.status in DEFINITIVE_STATUSES


class GitHubTransportError(GitHubError):
    """GitHub could not be reached or the response could not be read; kind names the cause."""

    def __init__(self, kind: str):
        super().__init__("GitHub request failed", kind=kind)
