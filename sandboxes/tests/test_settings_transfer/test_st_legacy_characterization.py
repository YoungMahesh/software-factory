"""Pin the pre-S5 transfer contract and its schema-1 migration into the spec."""

from sandbox.model_fallback._models import Policy

from st_support import document

ORCHESTRATION = "orchestration_spec"


def test_export_carries_moved_writing_model_and_prompts_only_in_the_spec(store, make_transfer):
    store.save_factory_settings("codex-luna", None, "Custom work template {{issues}}", "Custom improve prompt")

    exported = make_transfer(store).export()

    assert exported["sections"]["factory_settings"] == {"default_repository": None}
    assert exported["sections"][ORCHESTRATION]["customized"] == {
        "writing_model": {"selected": "codex-luna"},
        "prompts": {
            "work_on_issues_template": "Custom work template {{issues}}",
            "issue_improvement_prompt": "Custom improve prompt",
        },
    }
    assert "writing_model" not in exported["sections"]["factory_settings"]


def test_export_carries_model_fallback_only_in_the_spec(store, make_transfer):
    policy = Policy.model_validate({
        "enabled": True,
        "rules": [{"provider": "codex", "model": "gpt-6-luna", "sequence": [
            {"provider": "claude", "instance_id": "claudeAgent", "model": "claude-haiku-5-5"}
        ]}],
    })
    store.save_fallback_policy(policy)

    exported = make_transfer(store).export()
    assert "model_fallback" not in exported["sections"]
    assert exported["sections"][ORCHESTRATION]["customized"]["fallback"] == policy.model_dump()


def test_schema1_factory_and_fallback_values_migrate_into_spec_sections(target, make_transfer):
    policy = {
        "enabled": True,
        "rules": [{"provider": "codex", "model": "gpt-6-luna", "sequence": [
            {"provider": "claude", "instance_id": "claudeAgent", "model": "claude-haiku-5-5", "options": {}}
        ]}],
    }
    legacy = document(factory_settings={
        "writing_model": "codex-luna",
        "work_on_issues_template": "New template {{issues}}",
        "issue_improvement_prompt": "New improve prompt",
        "default_repository": None,
    }, model_fallback=policy)

    result = make_transfer(target).apply(legacy, [ORCHESTRATION])

    assert result["sections"][0]["outcome"] == "applied"
    effective = target.get_agent_config()[0]
    assert effective["writing_model"]["selected"] == "codex-luna"
    assert effective["prompts"] == {
        "work_on_issues_template": "New template {{issues}}",
        "issue_improvement_prompt": "New improve prompt",
    }
    assert effective["fallback"] == policy
