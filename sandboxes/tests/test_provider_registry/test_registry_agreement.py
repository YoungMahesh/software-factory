"""Agreement tests: explicit typed copies and the registry name the same Providers (ADR 0148 decisions 2, 3 and 5)."""

from typing import get_args

from sandbox.automations._models import Provider as AutomationProvider
from sandbox.providers import ids, pool_adapters, titles, with_automation, with_pool, with_quota
from sandbox.quotas import _runner
from sandbox.quotas._models import ProfileResult
from sandbox.quotas._policy import PingSettings


def test_ping_settings_fields_are_exactly_the_providers_with_a_quota():
    assert set(PingSettings.model_fields) == {row.id for row in with_quota()}


def test_quota_provider_literal_equals_the_registry_ids():
    literal = get_args(ProfileResult.model_fields["provider"].annotation)
    assert set(literal) == set(ids())


def test_automation_provider_literal_equals_the_providers_with_an_automation_entry():
    assert set(get_args(AutomationProvider)) == {row.id for row in with_automation()}


def test_every_quota_provider_has_an_opener_and_no_other_does():
    assert set(_runner._OPENERS) == {row.id for row in with_quota()}


def test_pool_adapters_name_the_same_provider_and_title_as_their_row():
    for row in with_pool():
        assert row.pool.name == row.id
        assert row.pool.title == row.title
    assert [adapter.name for adapter in pool_adapters()] == [row.id for row in with_pool()]


def test_title_maps_are_derived_from_the_registry():
    assert titles() == {"codex": "Codex", "claude": "Claude", "antigravity": "Antigravity", "opencode": "OpenCode"}


def test_every_pool_provider_maps_to_exactly_one_host_configuration_prefix_key():
    from sandbox.host_config import REGISTRY
    from sandbox.providers import pool_setting_key

    for row in with_pool():
        seeded = [key.name for key in REGISTRY.keys if row.pool.prefix_env in key.seed_env]
        assert seeded == [pool_setting_key(row.id)]
    assert {pool_setting_key(row.id) for row in with_pool()} == {"codex_pool_prefix", "claude_pool_prefix"}
