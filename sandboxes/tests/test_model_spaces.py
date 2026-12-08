"""Characterize the model spaces that deliberately do not share ``t3.models``.

Automation and Issue selections choose a Provider/model/Sign-in from the
Orchestration Spec. Two neighbours look similar but are different spaces, so
they stay on their own contracts rather than being forced through that rule.
"""

from __future__ import annotations

from sandbox.apps import FactoryStateStore
from sandbox.model_fallback import Choice, Policy
from sandbox.model_fallback._models import Rule
from sandbox.writing_model._catalog import writing_model_options


def test_model_fallback_choice_names_a_runtime_instance_not_a_sign_in():
    choice = Choice(
        provider="codex",
        instance_id="runtime-instance-id",
        model="not-in-the-t3-catalog",
        options={"reasoningEffort": "not-a-t3-option"},
    )
    policy = Policy(
        enabled=True,
        rules=[
            Rule(
                provider="codex",
                model="not-in-the-t3-catalog",
                sequence=[choice],
            )
        ],
    )

    assert choice.selection() == {
        "instanceId": "runtime-instance-id",
        "model": "not-in-the-t3-catalog",
        "options": {"reasoningEffort": "not-a-t3-option"},
    }
    assert policy.rules[0].sequence == [choice]


def test_writing_model_is_selected_by_writing_catalog_id_and_provider(tmp_path):
    store = FactoryStateStore(root_dir=tmp_path)
    options = {
        option.id: option
        for option in writing_model_options({}, store, selected="claude-haiku")
    }

    assert options["claude-haiku"].provider == "claudeAgent"
    assert options["claude-haiku"].default_thought_level == "medium"
    assert [level.id for level in options["claude-haiku"].thought_levels] == [
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
        "ultrathink",
    ]
    # ``claudeAgent`` is the Writing Model catalog's harness provider; the
    # Automation catalog's Provider literal and provider/model pairs differ.
    t3_pairs = {
        (row["provider"], row["model"])
        for row in store.get_agent_config()[0]["t3"]["models"]
    }
    assert ("claudeAgent", "claude-haiku-5-5") not in t3_pairs
