"""Isolated host state; nothing here reaches the network."""

import pytest

from opencode_support import FakeUsage
from sandbox.apps._store import FactoryStateStore
from sandbox.opencode import SignInService


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.delenv("FACTORY_BACKEND_LOCAL", raising=False)


@pytest.fixture
def usage():
    return FakeUsage()


@pytest.fixture
def service(tmp_path, usage):
    return SignInService(FactoryStateStore(tmp_path), usage)
