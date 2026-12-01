"""Isolated host state; nothing here reaches the network."""

import pytest

from host_config_support import FakeVerify, registry_with_credential
from sandbox.apps._store import FactoryStateStore
from sandbox.host_config import HostConfig

SEED_VARIABLES = (
    "DEFAULT_GIT_NAME", "DEFAULT_GIT_EMAIL", "DEFAULT_TIMEZONE", "MODAL_SANDBOX_TUNNEL_DOMAIN",
    "CLOUDFLARE_TUNNEL_DOMAIN", "SSH_AUTHORIZED_KEY", "TEST_TOKEN", "FACTORY_BACKEND_LOCAL",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for variable in SEED_VARIABLES:
        monkeypatch.delenv(variable, raising=False)


@pytest.fixture
def verify():
    return FakeVerify()


@pytest.fixture
def registry(verify, monkeypatch):
    """The real registry plus one credential; installed as the default so routes and launches use it too."""
    registry = registry_with_credential(verify)
    monkeypatch.setattr("sandbox.host_config._service.REGISTRY", registry)
    return registry


@pytest.fixture
def config(tmp_path, registry):
    return HostConfig(FactoryStateStore(tmp_path))

