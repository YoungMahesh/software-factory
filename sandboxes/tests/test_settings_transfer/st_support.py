"""Shared values for Settings Export tests: fake credentials, a registry that adds some, and file builders."""

from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.host_config import Key, REGISTRY, Registry

CREDENTIAL = "tok-live-0123456789abcd"
OTHER_CREDENTIAL = "tok-live-9876543210wxyz"
PREFIX_KEY = Key("pool_prefix", "Sign-in Pool prefix", seed_env=("TEST_POOL_PREFIX",))


def registry(*extra: Key) -> Registry:
    """The real registry, a credential, and whatever settings a later slice might add."""
    secret = Key("test_token", "Test token", secret=True, seed_env=("TEST_TOKEN",))
    return Registry(REGISTRY.keys + (secret,) + extra)


def catalog(store, *names: str) -> None:
    store.save_repo_catalog(RepositoryCatalogCache(org="acme", refreshed_at="2026-12-01T00:00:00Z", repos=[
        CachedGitHubRepo(full_name=name, name=name.split("/")[1], owner=name.split("/")[0]) for name in names
    ]))


def document(**sections) -> dict:
    return {"kind": "software-factory-settings-export", "schema_version": 1, "exported_at": "2026-12-01T00:00:00Z", "sections": sections}
