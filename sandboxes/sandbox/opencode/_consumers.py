"""Gate shared by the Builder model choices and the Writing Model options."""

import os
from collections.abc import Mapping

from ._service import SignInService


def is_available(env: Mapping[str, str], store=None) -> bool:
    """Whether OpenCode is offered: the host sign-in on the Factory Host, else the environment variable."""
    if os.environ.get("FACTORY_BACKEND_LOCAL") == "1":
        return SignInService(store).export() is not None
    return bool(env.get("OPENCODE_GO_API_KEY"))
