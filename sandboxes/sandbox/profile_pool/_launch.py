"""A launching sandbox's Sandbox Claims on both providers: claimed on enter, given back on any failure, bound on success.

Hosted launches reach the Profile Pool in-process; CLI launches reach the same transitions over the Factory Backend's
HTTP endpoints. Either way the launcher never writes a Profile Volume's owner.json.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from importlib import import_module
import os
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx
import modal

from sandbox.config import TIMEOUT_SECS

from ._adapter import ProviderAdapter
from ._backend import ModalBackend, PoolBackend
from ._models import Scope
from ._errors import ProfilePreviewChanged
from ._volumes import PoolProfile

PROVIDERS = ("codex", "claude")


class LocalTransport:
    """The Profile Pool in this process: the Factory Backend's own workers."""

    def __init__(self, pool):
        self.pool = pool

    def reserve(self, scope: dict, name: str, app: str, expected_prefix: str, *, expected=None):
        return self.pool.claim_for_sandbox(scope, name=name, app=app, expected_prefix=expected_prefix, expected=expected)

    def bind(self, scope: dict, label: str, name: str, app: str, sandbox_id: str) -> bool:
        return self.pool.bind_sandbox(scope, label=label, name=name, app=app, sandbox_id=sandbox_id)

    def release(self, scope: dict, label: str, name: str) -> str:
        return self.pool.release_failed_launch(scope, label=label, name=name)


class HttpTransport:
    """A CLI launch asking the Factory Backend to run the same transitions."""

    def __init__(self, adapter: ProviderAdapter, config: dict):
        endpoint = config.get("MODAL_SANDBOX_ENDPOINT_URL", "").rstrip("/")
        user, password = config.get("WEB_UI_USERNAME"), config.get("WEB_UI_PASSWORD")
        if not endpoint or not user or not password:
            raise RuntimeError(f"Saved {adapter.title} Profiles require MODAL_SANDBOX_ENDPOINT_URL and WEB_UI credentials for coordinated allocation")
        url = urlsplit(endpoint)
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise RuntimeError(f"{adapter.title} profile coordination requires an HTTPS Factory Backend endpoint")
        self.adapter, self.endpoint, self.auth = adapter, endpoint, (user, password)

    def _post(self, action: str, payload: dict) -> Any:
        response = httpx.post(f"{self.endpoint}/api/{self.adapter.name}-admin/sandbox/{action}",
                              json=payload, auth=self.auth, timeout=60)
        response.raise_for_status()
        return response.json()

    def reserve(self, scope: dict, name: str, app: str, expected_prefix: str, *, expected=None):
        try:
            payload = {**scope, "name": name, "app": app, "expected_prefix": expected_prefix}
            if expected is not None:
                payload["expected"] = expected.model_dump()
            return self._post("reserve", payload)
        except (httpx.HTTPError, ValueError):
            raise RuntimeError(f"{self.adapter.title} profile allocation could not be confirmed; refusing an uncoordinated attachment") from None

    def bind(self, scope: dict, label: str, name: str, app: str, sandbox_id: str) -> bool:
        return bool(self._post("bind", {**scope, "label": label, "name": name, "app": app, "sandbox_id": sandbox_id}).get("bound"))

    def release(self, scope: dict, label: str, name: str) -> str:
        return self._post("release", {**scope, "label": label, "name": name}).get("result", "unknown")


def default_transport(adapter: ProviderAdapter, config: dict):
    if os.environ.get("FACTORY_BACKEND_LOCAL") == "1" or not modal.is_local():
        from sandbox.apps._store import get_default_store
        return LocalTransport(get_default_store().profile_pool(adapter.name))
    return HttpTransport(adapter, config)


@dataclass
class _Claim:
    adapter: ProviderAdapter
    transport: Any
    scope: dict
    label: str


class LaunchClaims:
    """The Sandbox Claims one launch holds. `bind` commits them; leaving the block early gives them back."""

    def __init__(self, config: dict, request: Any, client: Any, env: dict, volumes: dict, tags: dict,
                 log: Callable[[str], None], backend: PoolBackend, transport_for: Callable):
        self.config, self.request, self.client = config, request, client
        self.env, self.volumes, self.tags, self.log = env, volumes, tags, log
        self.backend, self.transport_for = backend, transport_for
        self.claims: list[_Claim] = []
        self.committed = False

    def acquire(self) -> None:
        for provider in PROVIDERS:
            self._acquire(import_module(f"sandbox.{provider}_profiles").ADAPTER)

    def _acquire(self, adapter: ProviderAdapter) -> None:
        request, tags = self.request, self.tags
        prefix = adapter.pool_prefix(self.config.get(adapter.prefix_env, ""), request.testing)
        label = None
        reviewed = getattr(request, "profile_preview", None)
        expected = getattr(reviewed, adapter.name) if reviewed is not None else None
        if expected is not None and expected.configured != bool(prefix):
            raise ProfilePreviewChanged(f"{adapter.title} profiles changed. Review the refreshed profiles and launch again.")
        if prefix:
            self.env.update(adapter.status_access(self.config.get("MODAL_SANDBOX_ENDPOINT_URL", ""),
                                                  self.config.get(adapter.secret_env, ""),
                                                  request.profile, request.testing, TIMEOUT_SECS + 300))
            transport = self.transport_for(adapter, self.config)
            scope = Scope(profile=request.profile, testing=request.testing).model_dump()
            options = {"expected": expected} if expected is not None else {}
            selected = transport.reserve(scope, tags["instance_name"], tags["app_name"], prefix, **options)
            if selected:
                label = selected["label"]
                self.claims.append(_Claim(adapter, transport, scope, label))  # registered first: any failure below gives it back
                self._attach(adapter, selected, prefix)
        self.log(f"{adapter.title} profile: {label or 'none (manual sign-in)'}")

    def _attach(self, adapter: ProviderAdapter, selected: dict, prefix: str) -> None:
        volume = self.backend.open_volume(f"{selected['prefix']}-{selected['label'].lower()}",
                                          client=self.client, environment=selected["environment"])
        if selected["prefix"] != prefix:
            raise RuntimeError(f"{adapter.title} profile prefix differs from the Factory Backend configuration")
        volume.hydrate()
        if volume.object_id != selected["volume_id"]:
            raise RuntimeError(f"{adapter.title} profile reservation targets a different Modal workspace")
        adapter.attach(PoolProfile(selected["label"], volume, False, "in use", self.tags["instance_name"]),
                       self.env, self.volumes, self.tags)

    def label(self, provider: str) -> str | None:
        """The Profile label claimed for a provider, or None when it was left to a manual sign-in."""
        return next((claim.label for claim in self.claims if claim.adapter.name == provider), None)

    def bind(self, sandbox_id: str) -> None:
        """The sandbox exists: record its ID on each claim. A failed save stays reconcilable by name."""
        self.committed = True
        for claim in self.claims:
            try:
                bound = claim.transport.bind(claim.scope, claim.label, self.tags["instance_name"], self.tags["app_name"], sandbox_id)
            except Exception:
                bound = False
            if not bound:
                self.log(f"Could not save {claim.adapter.title} owner ID. The pending reservation can be reconciled by name.")

    def rollback(self) -> None:
        """Best-effort give-back of claims whose sandbox was never created; never raises."""
        if self.committed:
            return
        for claim in self.claims:
            try:
                result = claim.transport.release(claim.scope, claim.label, self.tags["instance_name"])
            except Exception:
                result = "unknown"
            title = claim.adapter.title
            if result == "cleared":
                self.log(f"Released {title} profile {claim.label}: the sandbox was never created.")
            elif result != "free":
                self.log(f"Kept the {title} profile {claim.label} claim ({result}). Use Refresh claim in the dashboard if it stays stuck.")


@contextmanager
def sandbox_claims(config: dict, request: Any, client: Any, env: dict, volumes: dict, tags: dict,
                   log: Callable[[str], None], *, enabled: bool = True, backend: PoolBackend | None = None,
                   transport_for: Callable | None = None):
    """Claims a Profile for each provider on enter (mounting it into `env`/`volumes`/`tags`), gives every claim back
    if the block fails before `bind`, and keeps them once `bind(sandbox_id)` records the created sandbox."""
    claims = LaunchClaims(config, request, client, env, volumes, tags, log, backend or ModalBackend(),
                          transport_for or default_transport)
    try:
        if enabled:
            claims.acquire()
        yield claims
    except BaseException:
        claims.rollback()
        raise
