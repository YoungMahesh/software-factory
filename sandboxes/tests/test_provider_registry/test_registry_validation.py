"""A registry with a bad row fails when it loads, before it ships (ADR 0148 decision 3)."""

import pytest

from sandbox import codex_profiles
from sandbox.providers import PROVIDERS
from sandbox.providers._registry import Automation, Provider, validate


def test_the_shipped_registry_is_valid_and_ordered_for_the_dashboard():
    validate(PROVIDERS)
    assert [row.id for row in PROVIDERS] == ["codex", "claude", "antigravity", "opencode"]


@pytest.mark.parametrize("rows, message", [
    ((Provider(id="codex", title="Codex"), Provider(id="codex", title="Other")), "more than once"),
    ((Provider(id="", title="Blank"),), "non-empty text"),
    ((Provider(id="opencode", title="OpenCode", quota="weekly"),), "unknown quota kind"),
    ((Provider(id="codex", title="Codex", quota="pool"),), "draws its quota from a pool"),
    ((Provider(id="claude", title="Claude", pool=codex_profiles.ADAPTER),), "another Provider"),
    ((Provider(id="codex", title="Codex", automation=Automation(driver="", binary="codex")),), "driver and binary"),
    ((Provider(id="codex", title="Codex", host_signin_files=()),), "lists no host sign-in files"),
])
def test_bad_rows_are_refused(rows, message):
    with pytest.raises(ValueError, match=message):
        validate(rows)
