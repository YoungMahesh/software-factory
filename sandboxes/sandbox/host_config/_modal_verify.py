"""Check a Modal token pair against Modal before it is stored, without creating, changing, or spending anything.

The check is Modal's own ``Client.verify``, the call ``modal token set`` makes: it opens a client with the pair and
sends one ``ClientHello`` request. That request reads the server's version and warnings, needs valid credentials, and
touches no app, sandbox, volume, or billable resource. Every outcome is reported with fixed text, because an
exception from the SDK or the network could carry the token.
"""

import logging
import threading
from collections.abc import Callable

from ._errors import Rejected, Unavailable

VERIFY_TIMEOUT_SECONDS = 20

logger = logging.getLogger(__name__)

# (token_id, token_secret) -> None; raises Rejected when Modal refuses the pair, Unavailable when it cannot be asked.
Verifier = Callable[[str, str], None]


def _hello(token_id: str, token_secret: str) -> None:
    import modal

    server_url = modal.config.config["server_url"]
    modal.Client.verify(server_url, (token_id, token_secret))


def verify_with_modal(token_id: str, token_secret: str) -> None:
    import modal

    outcome: list[BaseException | None] = []

    def run() -> None:
        try:
            _hello(token_id, token_secret)
            outcome.append(None)
        except BaseException as exc:  # noqa: BLE001 - classified below; nothing else may escape with the token
            outcome.append(exc)

    worker = threading.Thread(target=run, name="modal-token-verify", daemon=True)
    worker.start()
    worker.join(VERIFY_TIMEOUT_SECONDS)
    if not outcome:
        raise Unavailable("Modal did not answer in time, so these credentials were not checked. Try again.")
    error = outcome[0]
    if error is None:
        return
    if isinstance(error, modal.exception.AuthError):
        raise Rejected("Modal rejected this token ID and secret.") from None
    # Only the exception's type is logged: its text could include the credentials.
    logger.warning("Modal credential check failed: %s", type(error).__name__)
    raise Unavailable("Modal could not be reached, so these credentials were not checked. Try again.") from None
