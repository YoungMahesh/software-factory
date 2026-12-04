"""Core Orchestration Spec registry, defaults, persistence and migration contracts."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sandbox.agent_config._core import load_default, section_hash, validate_document
from sandbox.apps._store import FactoryStateStore
from sandbox.model_fallback._models import Policy
from shared.writing_model import DEFAULT_ENTRY, ENTRIES
from sandbox.config import CLAUDE_SUBAGENT_MODEL
from sandbox.automations._models import AUTOMATION_MODELS
from sandbox.apps._models import DEFAULT_ANTIGRAVITY_MODELS
from sandbox.writing_model._settings import DEFAULT_ISSUE_IMPROVEMENT_PROMPT, DEFAULT_WORK_ON_ISSUES_TEMPLATE
from sandbox.agent_config._routes import get_schema, validate_agent_config, YamlDocument
from sandbox.agent_config._core import yaml_text
from sandbox.agent_config import _routes
from sandbox.agent_config._models import Section, validate_registry
from pathlib import Path


def test_registry_and_builtin_default_validate():
    default = load_default()
    assert set(default) == {"subagents", "t3", "models", "writing_model", "fallback", "prompts", "opencode"}
    assert default["subagents"]["force_subagent_model"] == "claude-haiku-5-5"
    assert default["t3"]["default_thread_env_mode"] == "worktree"
    assert default["writing_model"]["selected"] == "antigravity-hydrogen-low"
    assert all(isinstance(section_hash(value), str) for value in default.values())


def test_builtin_default_characterizes_every_migrated_source():
    default = load_default()
    assert default["subagents"]["force_subagent_model"] == CLAUDE_SUBAGENT_MODEL
    assert default["subagents"]["roles"]["default"]["delegate"] == {
        "provider": "codex", "model": "gpt-6-luna", "effort": "xhigh"
    }
    assert default["subagents"]["roles"]["lookup"]["delegate"]["effort"] == "medium"
    assert default["subagents"]["roles"]["default"]["fallback"] == [
        {"provider": "claude", "model": "claude-haiku-5-5", "effort": "medium"}
    ]
    assert default["t3"]["default_thread_env_mode"] == "worktree"
    assert default["t3"]["models"] == list(AUTOMATION_MODELS)
    assert default["writing_model"]["selected"] == DEFAULT_ENTRY
    assert [entry["id"] for entry in default["models"]["writing"]] == list(ENTRIES)
    for entry in default["models"]["writing"]:
        source = ENTRIES[entry["id"]]
        assert (entry["provider"], entry["model"], entry["label"], entry["options"]) == (
            source["provider"], source["model"], source["label"], source["options"]
        )
    assert default["models"]["builder"][:3] == [entry.model_dump() for entry in DEFAULT_ANTIGRAVITY_MODELS]
    assert [(entry["provider"], entry["model"]) for entry in default["models"]["builder"][3:]] == [
        ("opencode", "default"), ("codex", "gpt-5.4"), ("claudeAgent", "claude-opus-5-5")
    ]
    assert default["prompts"]["work_on_issues_template"] == DEFAULT_WORK_ON_ISSUES_TEMPLATE
    assert default["prompts"]["issue_improvement_prompt"] == DEFAULT_ISSUE_IMPROVEMENT_PROMPT
    assert default["fallback"] == Policy().model_dump(mode="json")
    assert default["opencode"]["settings"]["mcp"]["exa"]["headers"]["x-api-key"] == "{env:EXA_API_KEY}"
    assert default["opencode"]["settings"]["mcp"]["context7"]["headers"]["CONTEXT7_API_KEY"] == "{env:CONTEXT7_API_KEY}"
    assert default["opencode"]["settings"]["provider"]["opencode-go"]["env"] == ["{env:OPENCODE_GO_API_KEY}"]


def test_registry_rejects_duplicate_names_and_missing_models():
    with pytest.raises(ValueError, match="unique"):
        validate_registry((Section("same", type("Model", (), {}), "One", "one"),
                           Section("same", type("Model", (), {}), "Two", "two")))
    with pytest.raises(ValueError, match="Pydantic model"):
        validate_registry((Section("missing", dict, "Missing", "no model"),))


def test_builtin_t3_defaults_match_the_repository_files():
    default = load_default()
    root = Path(__file__).resolve().parents[2]
    t3 = (root / "t3.json").read_text()
    startup = (root / "sandboxes/shared/startup.d/services/20-t3-server.sh").read_text()
    assert '"defaultThreadEnvMode": "worktree"' in t3
    assert 'settings["defaultThreadEnvMode"] = "worktree"' in startup
    codex = (root / "sandboxes/shared/codex-config.toml").read_text()
    claude = (root / "sandboxes/shared/claude-managed-memory.md").read_text()
    for source in (codex, claude):
        assert '"providerInstanceId":"codex","model":"gpt-6-luna","options":{"reasoningEffort":"xhigh"}' in source
        assert '"providerInstanceId":"claudeAgent","model":"claude-haiku-5-5"' in source


def test_unknown_section_and_literal_opencode_secret_are_refused():
    default = load_default()
    with pytest.raises(ValueError, match="unknown section"):
        validate_document({**default, "unknown": {}})
    bad = {**default, "opencode": {"settings": {"mcp": {"x": {"headers": {"key": "literal"}}}}}}
    with pytest.raises(ValueError, match="env:NAME"):
        validate_document(bad)


def test_store_imports_legacy_values_once_and_tracks_custom_sections(tmp_path):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    defaults = load_default()
    store.save_factory_settings(
        "codex-luna", None, "custom template", defaults["prompts"]["issue_improvement_prompt"]
    )
    store.save_fallback_policy(Policy(enabled=True))
    effective, state = store.get_agent_config()
    assert effective["writing_model"]["selected"] == "codex-luna"
    assert effective["prompts"]["work_on_issues_template"] == "custom template"
    assert state["writing_model"]["state"] == "customized"
    assert state["prompts"]["state"] == "customized"
    assert state["fallback"]["state"] == "customized"
    store.reset_agent_config_section("writing_model")
    assert store.get_agent_config()[1]["writing_model"]["state"] == "following"


def test_legacy_values_equal_to_builtin_remain_following(tmp_path):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    store.save_factory_settings("antigravity-hydrogen-low", None, None, None)
    store.save_fallback_policy(Policy())
    _, states = store.get_agent_config()
    assert states["writing_model"]["state"] == "following"
    assert states["prompts"]["state"] == "following"
    assert states["fallback"]["state"] == "following"


def test_noop_save_follows_default_and_hash_drift_is_reported(tmp_path, monkeypatch):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    default = load_default()
    store.save_agent_config({"writing_model": default["writing_model"]})
    assert store.get_agent_config()[1]["writing_model"]["state"] == "following"
    store.save_agent_config({"writing_model": {"selected": "codex-luna"}})
    from sandbox.agent_config import _state
    changed = {**default, "writing_model": {"selected": "codex-luna"}}
    monkeypatch.setattr(_state, "load_default", lambda: changed)
    assert store.get_agent_config()[1]["writing_model"]["default_changed"] is True


def test_schema_and_validate_routes_are_registry_derived():
    schema = get_schema()
    assert [section["name"] for section in schema["sections"]] == list(load_default())
    assert "selected" in schema["sections"][3]["schema"]["properties"]
    assert "description" in schema["sections"][3]["schema"]["properties"]["selected"]
    assert validate_agent_config(YamlDocument(yaml=yaml_text(load_default()))) == {"valid": True, "errors": []}


def test_invalid_multi_section_save_leaves_all_sections_unchanged(tmp_path):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    before, _ = store.get_agent_config()
    with pytest.raises(ValueError, match="unknown provider"):
        store.save_agent_config({
            "writing_model": {"selected": "codex-luna"},
            "subagents": {"roles": {"default": {
                "delegate": {"provider": "missing", "model": "x", "effort": "low"},
                "fallback": [],
            }}, "force_subagent_model": "off"},
        })
    after, _ = store.get_agent_config()
    assert after == before


def test_http_routes_read_validate_save_atomically_and_reset(tmp_path, monkeypatch):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    monkeypatch.setattr(_routes, "_store", lambda: store)
    app = FastAPI()
    app.include_router(_routes.router)
    client = TestClient(app)
    assert client.get("/api/agent-config").status_code == 200
    payload = {
        "sections": {
            "writing_model": {"selected": "codex-luna"},
            "subagents": {"roles": {"default": {
                "delegate": {"provider": "missing", "model": "x", "effort": "low"},
            }}, "force_subagent_model": "off"},
        }
    }
    failed = client.put("/api/agent-config", json=payload)
    assert failed.status_code == 400
    assert failed.json()["detail"]["errors"][0]["section"] == "subagents"
    assert client.get("/api/agent-config").json()["sections"]["writing_model"]["state"] == "following"
    valid = client.put("/api/agent-config", json={"sections": {"writing_model": {"selected": "codex-luna"}}})
    assert valid.status_code == 200
    assert valid.json()["sections"]["writing_model"]["state"] == "customized"
    assert client.post("/api/agent-config/sections/writing_model/reset").json()["sections"]["writing_model"]["state"] == "following"


def _stored_record(store):
    from sandbox.agent_config._models import AgentConfigRecord

    with store._tx(read_only=True) as conn:
        return store._db_get_singleton(conn, "agent_config", AgentConfigRecord)


def test_saving_other_sections_keeps_the_default_changed_flag(tmp_path, monkeypatch):
    from sandbox.agent_config import _state

    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    default = load_default()
    custom_prompts = {**default["prompts"], "work_on_issues_template": "custom template"}
    store.save_agent_config({"prompts": custom_prompts})
    before = _stored_record(store).sections["prompts"]

    moved = {**default, "prompts": {**default["prompts"], "issue_improvement_prompt": "A newer default prompt"}}
    monkeypatch.setattr(_state, "load_default", lambda: moved)
    assert store.get_agent_config()[1]["prompts"]["default_changed"] is True

    # The raw editor saves the whole document; only the fallback section changes.
    document, _ = store.get_agent_config()
    document["fallback"] = Policy(enabled=True).model_dump(mode="json")
    store.save_agent_config(document, replace=True)
    _, states = store.get_agent_config()
    assert states["fallback"]["state"] == "customized"
    assert states["prompts"]["default_changed"] is True
    assert _stored_record(store).sections["prompts"] == before

    # The legacy Settings route re-sends the effective prompts and must not clear the flag either.
    store.save_factory_settings(
        "codex-luna", None, custom_prompts["work_on_issues_template"], custom_prompts["issue_improvement_prompt"]
    )
    assert store.get_agent_config()[1]["prompts"]["default_changed"] is True
    assert _stored_record(store).sections["prompts"] == before

    # Changing the section itself is a new save: it is stamped against the current default.
    store.save_agent_config({"prompts": {**custom_prompts, "work_on_issues_template": "edited again"}})
    assert store.get_agent_config()[1]["prompts"]["default_changed"] is False
