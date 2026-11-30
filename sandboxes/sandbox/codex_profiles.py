"""Codex adapter for the Profile Pool: credential layout, sandbox mount, and the status listing sandboxes read."""

from __future__ import annotations

from sandbox.profile_pool import ModalBackend, PoolProfile, ProviderAdapter, inspect_profiles

REFRESHER_LABEL = "B"
CODEX_HOME = "/root/.codex-profile"
AUTH_FILE = "/codex-home/auth.json"
STATUS_PATH = "/api/codex/profiles"

ADAPTER = ProviderAdapter(
    name="codex", title="Codex", prefix_env="CODEX_PROFILE_VOLUME_PREFIX", secret_env="CODEX_STATUS_SECRET",
    status_path=STATUS_PATH, home=CODEX_HOME, home_env="CODEX_HOME", mount_subpath="/codex-home",
    auth_file=AUTH_FILE,
)


# web.py serves the sandbox-facing status endpoint through these three names.
def list_profiles(prefix: str, client=None, *, create: bool = False, environment: str | None = None) -> list[PoolProfile]:
    return inspect_profiles(ADAPTER, ModalBackend(), prefix, client, create=create, environment=environment)


def pool_prefix(prefix: str, testing: bool) -> str:
    return ADAPTER.pool_prefix(prefix, testing)


def decode_status_access(token: str, secret: str) -> tuple[str | None, bool]:
    return ADAPTER.decode_status_access(token, secret)
