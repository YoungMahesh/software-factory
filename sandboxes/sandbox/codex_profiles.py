"""Workspace-scoped Codex volumes, owner reconciliation, and coordinated attachment."""

from __future__ import annotations

from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import modal
from sandbox._provider_profiles import owner_state as _shared_owner_state, inspect_volume, status_token, decode_status_token, pool_prefix as _shared_pool_prefix, record_owner, attach_profile

from sandbox.config import TIMEOUT_SECS

if TYPE_CHECKING:
    from sandbox.core import LaunchRequest

LABELS = ("A", "B", "C")
SANDBOX_LABELS = ("A", "C")
REFRESHER_LABEL = "B"
CODEX_HOME = "/root/.codex-profile"
OWNER = "/owner.json"
AUTH_FILE = "/codex-home/auth.json"
STATUS_PATH = "/api/codex/profiles"


@dataclass
class Profile:
    label: str
    volume: modal.Volume
    saved_login: bool
    state: str
    sandbox_name: str | None

    def status(self) -> dict:
        return {
            "profile": self.label, "saved_login": self.saved_login,
            "state": self.state, "sandbox": self.sandbox_name,
            "role": "quota refresher" if self.label == REFRESHER_LABEL else "sandbox",
        }

    def attach(self, env: dict, volumes: dict, tags: dict, *, reserved: bool = False) -> None:
        attach_profile(self, "codex", CODEX_HOME, env, volumes, tags, mount_subpath="/codex-home", reserved=reserved, sandbox_labels=SANDBOX_LABELS)

    def record(self, name: str, app: str, sandbox_id: str | None) -> None:
        record_owner(self.volume, OWNER, name, app, sandbox_id)


def _owner_state(volume: modal.Volume, client: modal.Client | None, *,
                 environment: str | None = None) -> tuple[str, str | None]:
    return _shared_owner_state(volume, client, OWNER, environment=environment, provider="codex")


def _inspect_profile(
    label: str,
    prefix: str,
    client: modal.Client | None,
    *,
    create: bool,
    environment: str | None,
) -> Profile:
    volume, saved, state, name = inspect_volume(prefix, label, client, AUTH_FILE, OWNER,
        environment=environment, create=create, provider="codex", owner_inspector=_owner_state)
    return Profile(label, volume, saved, state, name)


def list_profiles(
    prefix: str, client: modal.Client | None = None, *, create: bool = False,
    environment: str | None = None,
) -> list[Profile]:
    if not prefix:
        return []
    with ThreadPoolExecutor(max_workers=len(LABELS)) as executor:
        return list(
            executor.map(
                lambda label: _inspect_profile(
                    label, prefix, client, create=create, environment=environment,
                ),
                LABELS,
            )
        )


def select_profile(prefix: str, client: modal.Client | None) -> Profile | None:
    available = [p for p in list_profiles(prefix, client, create=True) if p.label in SANDBOX_LABELS and p.state == "available"]
    return next((p for p in available if p.saved_login), available[0] if available else None)


def status_access(
    endpoint: str, secret: str, profile: str | None, testing: bool, ttl: int,
) -> dict[str, str]:
    return status_token(endpoint, STATUS_PATH, secret, profile, testing, ttl, "codex")


def decode_status_access(token: str, secret: str) -> tuple[str | None, bool]:
    return decode_status_token(token, secret, "Codex")


def pool_prefix(prefix: str, testing: bool) -> str:
    return _shared_pool_prefix(prefix, testing)


def prepare_profile(config: dict[str, str], req: LaunchRequest, client: modal.Client | None,
                    env: dict, volumes: dict, tags: dict) -> Profile | None:
    prefix = pool_prefix(config.get("CODEX_PROFILE_VOLUME_PREFIX", ""), req.testing)
    if prefix:
        env.update(status_access(config.get("MODAL_SANDBOX_ENDPOINT_URL", ""),
                                 config.get("CODEX_STATUS_SECRET", ""),
                                 req.profile, req.testing, TIMEOUT_SECS + 300))
    profile = None
    if prefix:
        from sandbox.codex_login._launcher import reserve_sandbox
        selected = reserve_sandbox(config, req, tags)
        if selected:
            if selected["prefix"] != prefix:
                raise RuntimeError("Codex profile prefix differs from the Factory Backend configuration")
            volume = modal.Volume.from_name(f"{prefix}-{selected['label'].lower()}", version=2,
                client=client, environment_name=selected["environment"])
            volume.hydrate()
            if volume.object_id != selected["volume_id"]:
                raise RuntimeError("Codex profile reservation targets a different Modal workspace")
            profile = Profile(selected["label"], volume, False, "in use", tags["instance_name"])
            profile.attach(env, volumes, tags, reserved=True)
    return profile
