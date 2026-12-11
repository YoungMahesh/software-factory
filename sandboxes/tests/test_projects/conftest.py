"""Project tests use synthetic Factory Host settings, so they never depend on an operator's .env file.

The Project Store opens its remote record API from the endpoint and login in the environment or a .env file.
The shared fixture removes those variables; this fixture supplies synthetic values so the remote store can be
constructed on any machine. Real requests stay blocked by block_unmocked_http in the shared conftest.
"""

import pytest


@pytest.fixture(autouse=True)
def synthetic_factory_host_settings(monkeypatch):
    monkeypatch.setenv("MODAL_SANDBOX_ENDPOINT_URL", "https://factory-host.invalid")
    monkeypatch.setenv("WEB_UI_USERNAME", "unit-test")
    monkeypatch.setenv("WEB_UI_PASSWORD", "unit-test-password")
