"""Characterization and agreement tests for Orchestration Spec compiler outputs."""

import json
from pathlib import Path

from sandbox.agent_config._compiler import (
    CLAUDE_PATH, CLAUDE_SETTINGS_PATH, CODEX_PATH, compile_claude,
    compile_claude_subagent_model, compile_codex, compile_files, compile_opencode,
    compile_t3_defaults,
)
from sandbox.agent_config._core import load_default, resolve_writing_entry


CODEX_GOLDEN = """# Factory-managed sandbox defaults. User, project, and explicit spawn settings can override these.
# `delegate_task` inherits the caller's model unless `target` is passed, so the instruction asks for it.
developer_instructions = '''
Factory delegation default: when you call the T3 `delegate_task` tool and the user has not named a model or provider for the child, always pass `target` explicitly instead of inheriting your own model: {"providerInstanceId":"codex","model":"gpt-6-luna","options":{"reasoningEffort":"xhigh"}}, or "medium" for read-only lookups. If `codex` lists no `gpt-6-luna` in `orchestrator_capabilities`, use `{"providerInstanceId":"claudeAgent","model":"claude-haiku-5-5"}` and say so. If the user names a model or provider, use theirs. With neither available, stop and report to the operator (an unattended run reports `Needs decision`). Never omit `target` for delegated work.
'''

[agents]
default_subagent_model = "gpt-6-luna"
default_subagent_reasoning_effort = "xhigh"
"""


CLAUDE_GOLDEN = '''# Factory delegation default

When you call the T3 `delegate_task` tool and the user has not named a model or provider for the child, always pass `target` explicitly instead of inheriting your own model: `{"providerInstanceId":"codex","model":"gpt-6-luna","options":{"reasoningEffort":"xhigh"}}`, or "medium" for read-only lookups. If `codex` lists no `gpt-6-luna` in `orchestrator_capabilities`, use `{"providerInstanceId":"claudeAgent","model":"claude-haiku-5-5"}` and say so. If the user names a model or provider, use theirs. With neither available, stop and report to the operator (an unattended run reports `Needs decision`). Never omit `target` for delegated work.
'''


OPENCODE_GOLDEN = {
    "$schema": "https://opencode.ai/config.json",
    "websearch": {"provider": "exa"},
    "lsp": True,
    "provider": {"opencode-go": {"env": ["OPENCODE_GO_API_KEY"]}},
    "formatter": {
        "ruff": {"disabled": True},
        "uv": {"disabled": True},
        "prettier": {
            "disabled": False,
            "extensions": [".ts", ".tsx", ".js", ".jsx", ".json", ".css", ".md"],
            "command": ["pnpm", "exec", "prettier", "--write", "$FILE"],
        },
    },
    "mcp": {
        "context7": {"type": "remote", "url": "https://mcp.context7.com/mcp", "oauth": False,
                     "headers": {"CONTEXT7_API_KEY": "{env:CONTEXT7_API_KEY}"}, "enabled": True},
        "playwright": {"type": "local", "command": ["npx", "@playwright/mcp@latest", "--browser", "chrome",
                                                         "--headless", "--no-sandbox"], "enabled": True},
        "chrome-devtools": {"type": "local", "command": ["npx", "-y", "chrome-devtools-mcp@latest", "--headless",
                                                              "--chrome-arg=--no-sandbox",
                                                              "--chrome-arg=--disable-dev-shm-usage"]},
    },
}


def _parse_jsonc(text: str) -> dict:
    output, quoted, escaped, comment = [], False, False, False
    for index, char in enumerate(text):
        next_char = text[index + 1] if index + 1 < len(text) else ""
        if comment:
            if char == "\n":
                comment = False
                output.append(char)
            continue
        if quoted:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            continue
        if char == '"':
            quoted = True
            output.append(char)
        elif char == "/" and next_char == "/":
            comment = True
        else:
            output.append(char)
    return json.loads("".join(output))


def test_characterizes_current_outputs_before_compiler_replacement():
    root = Path(__file__).resolve().parents[2]
    assert compile_claude_subagent_model(load_default()) == "claude-haiku-5-5"
    t3_config = json.loads((root / "t3.json").read_text())
    assert t3_config["defaultThreadEnvMode"] == load_default()["t3"]["default_thread_env_mode"]


def test_builtin_default_compiles_to_characterized_artifacts():
    default = load_default()
    assert compile_codex(default) == CODEX_GOLDEN
    assert compile_claude(default) == CLAUDE_GOLDEN
    selected = resolve_writing_entry(default)
    assert compile_t3_defaults(default) == {
        "defaultThreadEnvMode": "worktree",
        "favorites": [{"provider": "opencode", "model": "opencode-go/deepseek-v4.1-flash"}],
        "writingModelEntry": selected,
    }
    assert selected["model"] == "gemini-4-hydrogen"
    assert selected["options"] == [{"id": "thought_level", "value": "low"}]
    assert _parse_jsonc(compile_opencode(default)) == OPENCODE_GOLDEN
    assert json.loads(compile_files(default)[CLAUDE_SETTINGS_PATH]) == {
        "env": {"CLAUDE_CODE_SUBAGENT_MODEL": "claude-haiku-5-5"}
    }
    default["subagents"]["force_subagent_model"] = "off"
    assert compile_claude_subagent_model(default) is None
    assert json.loads(compile_files(default)[CLAUDE_SETTINGS_PATH]) == {"env": {}}
    default["t3"]["favorites"] = []
    assert "favorites" not in compile_t3_defaults(default)


def test_native_websearch_is_the_only_exa_surface():
    config = _parse_jsonc(compile_opencode(load_default()))

    assert config["websearch"] == {"provider": "exa"}
    assert "exa" not in config["mcp"]


def test_provider_registry_maps_claude_spec_id_to_t3_driver():
    document = load_default()
    document["subagents"]["roles"]["default"]["delegate"] = {
        "provider": "claude", "model": "claude-sonnet-5-5", "effort": "high",
    }
    assert '"providerInstanceId":"claudeAgent","model":"claude-sonnet-5-5"' in compile_claude(document)


def test_a_delegate_on_another_provider_never_becomes_the_codex_subagent_model():
    from copy import deepcopy

    document = deepcopy(load_default())
    role = document["subagents"]["roles"]["default"]
    role["delegate"] = {"provider": "claude", "model": "claude-sonnet-5-5", "effort": "high"}
    codex = compile_codex(document)
    # Codex subagents cannot leave Codex: [agents] keeps the role's native Codex model and drops the effort.
    assert 'default_subagent_model = "gpt-6-luna"' in codex
    assert "claude-sonnet-5-5" not in codex.split("[agents]")[1]
    assert "default_subagent_reasoning_effort" not in codex
    # The capability name is the T3 driver id, not the registry id.
    assert "If `claudeAgent` lists no `claude-sonnet-5-5`" in codex

    role["native"] = None
    assert "[agents]" not in compile_codex(document)


def test_run_selected_subagent_overrides_the_delegation_default_without_a_fallback():
    from types import SimpleNamespace

    selection = SimpleNamespace(provider="claude", sign_in_id="reviewer", model="claude-sonnet-5",
                                options={"effort": "xhigh"})
    files = compile_files(load_default(), run_selection=selection)
    codex, claude = files[CODEX_PATH], files[CLAUDE_PATH]
    assert "gpt-6-luna" not in codex
    assert "claude-haiku-5-5" not in claude
    assert '"providerInstanceId":"claudeAgent","model":"claude-sonnet-5","options":{"effort":"xhigh"}' in claude
    assert "Do not use provider-native subagents" in codex
    assert json.loads(files[CLAUDE_SETTINGS_PATH]) == {
        "env": {"CLAUDE_CODE_SUBAGENT_MODEL": "claude-sonnet-5"}
    }


def test_run_selection_uses_the_resolved_t3_instance_when_available():
    from types import SimpleNamespace

    selection = SimpleNamespace(provider="claude", sign_in_id="reviewer",
                                model="claude-sonnet-5", options={"effort": "high"})
    files = compile_files(load_default(), run_selection=selection,
                          run_instance_id="host-reviewer")
    assert '"providerInstanceId":"host-reviewer","model":"claude-sonnet-5"' in files[CLAUDE_PATH]
    assert "claudeAgent" not in files[CLAUDE_PATH]


def test_run_selected_codex_subagent_sets_native_defaults_and_keeps_options():
    from types import SimpleNamespace

    selection = SimpleNamespace(provider="codex", sign_in_id="primary", model="gpt-run",
                                options={"reasoningEffort": "max"})
    codex = compile_files(load_default(), run_selection=selection)[CODEX_PATH]
    assert 'default_subagent_model = "gpt-run"' in codex
    assert 'default_subagent_reasoning_effort = "max"' in codex
    assert "gpt-6-luna" not in codex
    assert '"providerInstanceId":"codex","model":"gpt-run","options":{"reasoningEffort":"max"}' in codex


def test_every_provider_env_list_is_unwrapped_not_only_opencode_go():
    from copy import deepcopy

    document = deepcopy(load_default())
    document["opencode"]["settings"]["provider"]["other"] = {"env": ["{env:OTHER_API_KEY}", "PLAIN"]}
    provider = _parse_jsonc(compile_opencode(document))["provider"]
    assert provider["other"]["env"] == ["OTHER_API_KEY", "PLAIN"]
    assert provider["opencode-go"]["env"] == ["OPENCODE_GO_API_KEY"]


def test_subagent_compiler_supports_hydrogen_and_deepseek_with_provider_options():
    from copy import deepcopy

    for provider, model, option_key, effort in [
        ("antigravity", "gemini-4-hydrogen", "thought_level", "high"),
        ("opencode", "opencode-go/deepseek-v4.1-flash", "variant", "max"),
        ("claude", "claude-haiku-5-5", "effort", "ultrathink"),
    ]:
        document = deepcopy(load_default())
        document["subagents"]["roles"]["default"]["delegate"] = {
            "provider": provider, "model": model, "effort": effort,
        }
        document["subagents"]["roles"]["lookup"]["delegate"] = {
            "provider": provider, "model": model, "effort": effort,
        }
        compiled = compile_claude(document)
        assert f'"model":"{model}"' in compiled
        assert f'"options":{{"{option_key}":"{effort}"}}' in compiled
        assert f', or "{effort}" for read-only lookups.' in compiled
        if provider == "claude":
            # Same provider/model as fallback[0]: never tell the agent to fall back to itself.
            assert "lists no `claude-haiku-5-5`" not in compiled
