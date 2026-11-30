"""Profile Pool: Sandbox Claims, Quota Refresher holds and Login Attempt holds on a provider's Profiles A, B and C.

Interface (one pool per provider, from `FactoryStateStore.profile_pool("codex" | "claude")`):

- `status(scope)` the Pool View.
- Sandbox Claim: `claim_for_sandbox`, `bind_sandbox`, `release_failed_launch`, `refresh_claim`; launchers use the
  scoped `sandbox_claims(...)` instead, which claims on enter, gives back on failure and binds on success.
- Quota Refresher hold: `with pool.refresher_hold() as hold`; `hold.files`, `hold.rotate(files)`.
- Login Attempt hold: `begin_login(scope, label)`, then `pool.login(scope, label, attempt_id)` for the provider's steps.

Seams: `ProviderAdapter` (Codex, Claude) and `PoolBackend` (Modal, in-memory).
"""

from ._adapter import ProviderAdapter
from ._backend import ModalBackend, PoolBackend
from ._core import build_pool_view
from ._errors import PoolError, ProfilePreviewChanged, ProfileUnavailable, SavedLoginMissing, SavedLoginUnreadable
from ._launch import sandbox_claims
from ._login import LoginHold
from ._models import LOGIN_PREFIX, PENDING, AttemptBase, AttemptIndex, PoolView, ProfileView, RecordBase, Scope, now, SandboxProfilePreview, SandboxProfilesPreview
from ._pool import ProfilePool, ProfilePoolStateMixin
from ._refresher import RefresherHold
from ._routes import mount_pool_routes
from ._volumes import RESERVATION_GRACE, PoolProfile, inspect_profiles

__all__ = [
    "AttemptBase", "AttemptIndex", "LOGIN_PREFIX", "LoginHold", "PENDING", "ModalBackend", "PoolBackend", "PoolError", "PoolProfile", "PoolView",
    "ProfilePool", "ProfilePoolStateMixin", "ProfilePreviewChanged", "ProfileUnavailable", "ProfileView", "ProviderAdapter", "RESERVATION_GRACE",
    "SandboxProfilePreview", "SandboxProfilesPreview",
    "RecordBase", "RefresherHold", "SavedLoginMissing", "SavedLoginUnreadable", "Scope", "build_pool_view",
    "inspect_profiles", "mount_pool_routes", "now", "sandbox_claims",
]
