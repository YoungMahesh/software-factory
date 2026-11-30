"""Claude adapter for the Profile Pool: credential layout, sandbox mount, and the status listing sandboxes read."""

from __future__ import annotations

from sandbox.profile_pool import ModalBackend, PoolProfile, ProviderAdapter, inspect_profiles

REFRESHER_LABEL = "B"
CLAUDE_HOME = "/root/.claude-profile"
AUTH_FILE = "/claude-home/.credentials.json"
CONFIG_FILE = "/claude-home/.claude.json"
STATUS_PATH = "/api/claude/profiles"

ADAPTER = ProviderAdapter(
    name="claude", title="Claude", prefix_env="CLAUDE_PROFILE_VOLUME_PREFIX", secret_env="CLAUDE_STATUS_SECRET",
    status_path=STATUS_PATH, home=CLAUDE_HOME, home_env="CLAUDE_CONFIG_DIR", mount_subpath="/claude-home",
    auth_file=AUTH_FILE, config_file=CONFIG_FILE,
)


# web.py serves the sandbox-facing status endpoint through these three names.
def list_profiles(prefix: str, client=None, *, create: bool = False, environment: str | None = None) -> list[PoolProfile]:
    return inspect_profiles(ADAPTER, ModalBackend(), prefix, client, create=create, environment=environment)


def pool_prefix(prefix: str, testing: bool) -> str:
    return ADAPTER.pool_prefix(prefix, testing)


def decode_status_access(token: str, secret: str) -> tuple[str | None, bool]:
    return ADAPTER.decode_status_access(token, secret)
