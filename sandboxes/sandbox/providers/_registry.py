"""The Provider Registry: one row per Factory Provider, in dashboard order (ADR 0149, principle 12).

A row declares the facts that were once copied into the title maps, credential-file maps, driver maps,
pool tuples and loops. Small interpreters read it through `__init__.py`. Codex and Claude rows reference
their existing `ProviderAdapter`, which stays the Profile Pool seam.
"""

from __future__ import annotations

from dataclasses import dataclass

from sandbox.claude_profiles import ADAPTER as _CLAUDE_POOL
from sandbox.codex_profiles import ADAPTER as _CODEX_POOL
from sandbox.host_config import REGISTRY as _HOST_REGISTRY
from sandbox.profile_pool import ProviderAdapter

# Order in which the Quota Refresher opens accounts: each kind in turn, registry order within a kind.
QUOTA_KINDS = ("accounts", "pool", "signin")


@dataclass(frozen=True)
class Automation:
    """The T3 driver name and the image binary an Automation Task uses for a Provider."""

    driver: str
    binary: str


@dataclass(frozen=True)
class Provider:
    id: str
    title: str
    pool: ProviderAdapter | None = None
    quota: str | None = None
    automation: Automation | None = None
    host_signin_files: tuple[str, ...] | None = None
    device_signin: bool = False


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        id="codex",
        title="Codex",
        pool=_CODEX_POOL,
        quota="pool",
        automation=Automation(driver="codex", binary="codex"),
        host_signin_files=("auth.json",),
        device_signin=True,
    ),
    Provider(
        id="claude",
        title="Claude",
        pool=_CLAUDE_POOL,
        quota="pool",
        automation=Automation(driver="claudeAgent", binary="claude"),
        host_signin_files=(".credentials.json", ".claude.json"),
    ),
    Provider(
        id="antigravity",
        title="Antigravity",
        quota="accounts",
        automation=Automation(driver="antigravity", binary="antigravity"),
    ),
    Provider(
        id="opencode",
        title="OpenCode",
        quota="signin",
        automation=Automation(driver="opencode", binary="opencode"),
    ),
)


def validate(rows: tuple[Provider, ...]) -> None:
    """Refuse a registry with an empty, repeated or dangling identifier, or a malformed row."""
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row.id, str) or not row.id:
            raise ValueError("Provider id must be non-empty text")
        if row.id in seen:
            raise ValueError(f"Provider id {row.id!r} is declared more than once")
        seen.add(row.id)
        if not row.title:
            raise ValueError(f"Provider {row.id!r} needs a title")
        if row.quota not in (None, *QUOTA_KINDS):
            raise ValueError(
                f"Provider {row.id!r} has unknown quota kind {row.quota!r}"
            )
        if row.quota == "pool" and row.pool is None:
            raise ValueError(
                f"Provider {row.id!r} draws its quota from a pool it does not declare"
            )
        if row.pool is not None and (
            row.pool.name != row.id or row.pool.title != row.title
        ):
            raise ValueError(
                f"Provider {row.id!r} references a pool adapter for another Provider"
            )
        if row.automation is not None and not (
            row.automation.driver and row.automation.binary
        ):
            raise ValueError(
                f"Provider {row.id!r} needs an automation driver and binary"
            )
        if row.host_signin_files is not None and not row.host_signin_files:
            raise ValueError(f"Provider {row.id!r} lists no host sign-in files")


validate(PROVIDERS)
_BY_ID = {row.id: row for row in PROVIDERS}


def get(provider_id: str) -> Provider:
    return _BY_ID[provider_id]


def ids() -> tuple[str, ...]:
    return tuple(row.id for row in PROVIDERS)


def titles() -> dict[str, str]:
    return {row.id: row.title for row in PROVIDERS}


def with_pool() -> tuple[Provider, ...]:
    return tuple(row for row in PROVIDERS if row.pool is not None)


def pool_ids() -> tuple[str, ...]:
    return tuple(row.id for row in with_pool())


def pool_adapters() -> tuple[ProviderAdapter, ...]:
    return tuple(row.pool for row in with_pool())


def with_automation() -> tuple[Provider, ...]:
    return tuple(row for row in PROVIDERS if row.automation is not None)


def with_quota(kind: str | None = None) -> tuple[Provider, ...]:
    return tuple(
        row for row in PROVIDERS if row.quota is not None and kind in (None, row.quota)
    )


def host_signin_files() -> dict[str, set[str]]:
    return {
        row.id: set(row.host_signin_files)
        for row in PROVIDERS
        if row.host_signin_files is not None
    }


def _pool_setting_key(row: Provider) -> str:
    """The one Host Configuration key that edits this pool's prefix, found by the variable it is seeded from."""
    keys = [key for key in _HOST_REGISTRY.keys if row.pool.prefix_env in key.seed_env]
    if len(keys) != 1 or keys[0].type != "volume-prefix":
        raise ValueError(
            f"Provider {row.id!r} needs exactly one volume-prefix Host Configuration key seeded from {row.pool.prefix_env}"
        )
    return keys[0].name


# Derived once, at load: a pool whose prefix has no single Host Configuration key refuses to import.
_POOL_SETTING_KEYS = {row.id: _pool_setting_key(row) for row in with_pool()}


def pool_setting_key(provider_id: str) -> str:
    """The Host Configuration key the dashboard edits for this Provider's Sign-in Pool prefix."""
    return _POOL_SETTING_KEYS[provider_id]
