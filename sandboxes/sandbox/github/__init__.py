"""One GitHub access seam: shared auth, redirect, pagination and failure policy."""

from ._client import DEFAULT_API_URL, DEFAULT_API_VERSION, GitHubClient
from ._errors import DEFINITIVE_STATUSES, GitHubError, GitHubTransportError
from ._links import next_link
from ._transport import (
    DEFAULT_TIMEOUT_SECONDS,
    GitHubRequest,
    GitHubResponse,
    HttpxTransport,
    Transport,
)

__all__ = [
    "DEFAULT_API_URL",
    "DEFAULT_API_VERSION",
    "DEFAULT_TIMEOUT_SECONDS",
    "DEFINITIVE_STATUSES",
    "GitHubClient",
    "GitHubError",
    "GitHubRequest",
    "GitHubResponse",
    "GitHubTransportError",
    "HttpxTransport",
    "Transport",
    "next_link",
]
