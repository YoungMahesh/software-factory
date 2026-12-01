"""The runtime GitHub token and organization, resolved from the store when used (ADR 0130, decisions 4 and 6).

The deployment copies of ``GH_TOKEN`` and ``GH_ORG_NAME`` stay in ``.env`` for deployment workers and are not read here.
"""

from collections.abc import MutableMapping

from ._launch import on_factory_host
from ._service import HostConfig


def github_token() -> str | None:
    """The saved GitHub token, or ``None``. A removed token is not replaced by the environment's."""
    return HostConfig().resolve("gh_token") or None


def github_org() -> str | None:
    return HostConfig().resolve("gh_org_name") or None


def overlay_github(env: MutableMapping[str, str]) -> MutableMapping[str, str]:
    """On a Factory Host, make ``env`` carry the stored token and organization (and drop stale environment copies)."""
    if not on_factory_host():
        return env
    config = HostConfig()
    for variable, key in (("GH_TOKEN", "gh_token"), ("GH_ORG_NAME", "gh_org_name")):
        value = config.resolve(key)
        if value:
            env[variable] = value
        else:
            env.pop(variable, None)
    for alias in ("GITHUB_TOKEN", "GH_ORG"):
        env.pop(alias, None)
    return env
