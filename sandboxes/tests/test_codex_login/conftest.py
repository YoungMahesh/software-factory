"""Codex login tests drive the shared Profile Pool fixture."""

import pytest


@pytest.fixture
def pool(codex_pool):
    return codex_pool
