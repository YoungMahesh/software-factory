"""The seam to Modal: workspace scope, Volumes, sandbox liveness and the clock. Modal and in-memory adapters."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from typing import Any, Protocol

import modal

# What a recorded Sandbox Claim's sandbox is doing, as far as the backend can verify.
RUNNING, FINISHED, ABSENT, MISMATCHED, UNKNOWN = "running", "finished", "absent", "mismatched", "unknown"


class PoolBackend(Protocol):
    def now(self) -> datetime: ...

    def active_profile(self) -> str | None:
        """The Modal Profile used when a request names none."""

    def resolve_scope(self, profile: str | None) -> tuple[str | None, str, Any]:
        """(Modal Profile, environment, client); raises ValueError unless exactly one configured profile applies."""

    def open_volume(self, name: str, *, client: Any, environment: str | None, create: bool = False) -> Any: ...

    def sandbox_liveness(self, owner: dict, *, client: Any, environment: str | None, tag: str) -> str:
        """One of running, finished, absent, mismatched (a different sandbox answers to the name), unknown."""


class ModalBackend:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def active_profile(self) -> str | None:
        from sandbox.profiles import get_active_profile_name
        return get_active_profile_name()

    def resolve_scope(self, profile: str | None) -> tuple[str | None, str, Any]:
        from sandbox.profiles import get_active_profile_name, get_client_for_profile, load_profiles_config
        configured = load_profiles_config()
        profile = profile or get_active_profile_name()
        if profile == "all" or (profile and profile not in configured):
            raise ValueError("Choose one configured Modal Profile")
        environment = configured.get(profile, {}).get("environment") or os.environ.get("MODAL_ENVIRONMENT", "main")
        return profile, environment, get_client_for_profile(profile) if profile else None

    def open_volume(self, name: str, *, client: Any, environment: str | None, create: bool = False) -> Any:
        options = {"environment_name": environment} if environment else {}
        return modal.Volume.from_name(name, version=2, create_if_missing=create, client=client, **options)

    def sandbox_liveness(self, owner: dict, *, client: Any, environment: str | None, tag: str) -> str:
        try:
            sandbox = self._lookup(owner, client, environment, tag)
            if sandbox is None:
                return MISMATCHED
            return RUNNING if sandbox.poll() is None else FINISHED
        except modal.exception.NotFoundError:
            return ABSENT
        except (KeyError, ValueError, TypeError, modal.exception.Error):
            return UNKNOWN

    @staticmethod
    def _lookup(owner: dict, client: Any, environment: str | None, tag: str):
        name = owner["name"]
        if owner.get("id"):
            try:
                return modal.Sandbox.from_id(owner["id"], client=client)
            except modal.exception.InvalidError:
                # A malformed recorded ID cannot identify a sandbox. Verify the saved name instead;
                # lookup/auth failures still propagate and keep the claim unavailable.
                pass
        options = {"environment_name": environment} if environment else {}
        sandbox = modal.Sandbox.from_name(owner["app"], name, include_terminated=True, client=client, **options)
        return sandbox if sandbox.get_tags().get(tag) == name else None
