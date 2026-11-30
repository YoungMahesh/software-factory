"""The Profile Pool: one provider's three Profiles, the holds that can be placed on them, and the store they live in."""

from __future__ import annotations

from typing import Any

from ._adapter import ProviderAdapter
from ._backend import ModalBackend, PoolBackend
from ._claims import ClaimVerbs
from ._login import LoginVerbs
from ._refresher import RefresherVerbs


class ProfilePool(ClaimVerbs, RefresherVerbs, LoginVerbs):
    """Grants and fences Sandbox Claims, Quota Refresher holds and Login Attempt holds on a provider's Profiles.

    Every transition runs under the Factory state store's lock; nothing outside the pool writes a Profile Volume's
    owner.json or credential files. The provider is an adapter, Modal is a backend, and both are injected.
    """


_MODAL = ModalBackend()


class ProfilePoolStateMixin:
    """FactoryStateStore's way to a Profile Pool. Tests replace `profile_backend` with an in-memory backend."""

    profile_backend: PoolBackend | None = None

    def profile_pool(self, provider: str) -> ProfilePool:
        from importlib import import_module
        adapter: ProviderAdapter = import_module(f"sandbox.{provider}_profiles").ADAPTER
        return ProfilePool(self, adapter, self.profile_backend or _MODAL)
