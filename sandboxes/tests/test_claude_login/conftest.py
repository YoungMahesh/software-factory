"""Claude login tests drive the shared Profile Pool fixture."""

import pytest


@pytest.fixture
def pool(claude_pool):
    return claude_pool
