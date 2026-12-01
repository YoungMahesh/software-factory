"""Launch paths on a Factory Host or Local Factory read the store; local CLI launches keep the environment."""

import json
import os
from collections.abc import Callable

from ._modal_model import DEFAULT_ENVIRONMENT
from ._modal_profiles import ModalProfiles
from ._service import HostConfig


def on_factory_host() -> bool:
    return os.environ.get("FACTORY_BACKEND_LOCAL") == "1"


def ssh_public_key(fallback: Callable[[], str]) -> str:
    """The stored key, else the tracked ``shared/ssh-key.pub`` (the registry default), on a host."""
    if on_factory_host():
        return HostConfig().resolve("ssh_public_key") or fallback()
    return fallback()


def git_identity(fallback: Callable[[], dict[str, str]]) -> dict[str, str]:
    if not on_factory_host():
        return fallback()
    config = HostConfig()
    identity: dict[str, str] = {}
    if name := config.resolve("git_name"):
        identity.update(GIT_AUTHOR_NAME=name, GIT_COMMITTER_NAME=name, DEFAULT_GIT_NAME=name)
    if email := config.resolve("git_email"):
        identity.update(GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_EMAIL=email, DEFAULT_GIT_EMAIL=email)
    return identity


def timezone(fallback: Callable[[], str]) -> str:
    """A host has no maintainer default: with nothing saved the sandbox runs in UTC."""
    if not on_factory_host():
        return fallback()
    return HostConfig().resolve("timezone") or "UTC"


def tunnel_domain(fallback: Callable[[], str]) -> str:
    if not on_factory_host():
        return fallback()
    return HostConfig().resolve("tunnel_domain") or ""


def modal_tokens() -> str | None:
    """The stored Modal Profiles as the MODAL_TOKENS JSON a sandbox reads, or ``None`` when there are none."""
    entries = ModalProfiles().entries()
    if not entries:
        return None
    return json.dumps([
        {"name": entry.name, "token_id": entry.token_id, "token_secret": entry.token_secret,
         "environment": entry.environment or DEFAULT_ENVIRONMENT, **({"active": True} if entry.default else {})}
        for entry in entries
    ])


def apply_to_secrets(filtered: dict[str, str]) -> None:
    """Override the environment-derived launch secrets with the store, even when a value is unset."""
    if tokens := modal_tokens():
        filtered["MODAL_TOKENS"] = tokens
    else:
        filtered.pop("MODAL_TOKENS", None)
    for variable, value in HostConfig().launch_env().items():
        if value:
            filtered[variable] = value
        else:
            filtered.pop(variable, None)
