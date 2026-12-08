"""Check a GitHub token against GitHub before it is stored, with one read-only request.

The check is ``GET https://api.github.com/user``: it needs a valid token, reads only the authenticated account, writes
nothing, and works for classic and fine-grained personal access tokens. GitHub answers 401 for a token it does not
accept. Every outcome is reported with fixed text, because an exception from the network layer could carry the token.
"""

import logging
from collections.abc import Callable

from sandbox.github import GitHubClient

from ._errors import Rejected, Unavailable

VERIFY_URL = "https://api.github.com/user"
VERIFY_TIMEOUT_SECONDS = 10

logger = logging.getLogger(__name__)

# token -> HTTP status of the check; raises OSError when GitHub cannot be reached.
Request = Callable[[str], int]


def request_user(token: str) -> int:
    client = GitHubClient(
        token,
        user_agent="software-factory-control-plane",
        timeout=VERIFY_TIMEOUT_SECONDS,
    )
    return client.send("GET", VERIFY_URL).status


def verify_github_token(token: str, request: Request | None = None) -> None:
    """Raise ``Rejected`` when GitHub refuses the token and ``Unavailable`` when it cannot be asked."""
    ask = request or request_user
    try:
        status = ask(token)
    except Exception as exc:  # noqa: BLE001 - classified below; nothing may escape with the token
        # Only the exception's type is logged: its text could include the token.
        logger.warning("GitHub token check failed: %s", type(exc).__name__)
        raise Unavailable("GitHub could not be reached, so this token was not checked. Try again.") from None
    if status == 200:
        return
    if status == 401:
        raise Rejected("GitHub rejected this token. Check that it is correct and has not expired or been revoked.")
    if status in (403, 429):
        raise Unavailable("GitHub declined the check (a rate limit or access restriction), so this token was not checked. Try again later.")
    logger.warning("GitHub token check returned HTTP %s", status)
    raise Unavailable("GitHub could not check this token right now. Try again.")
