from unittest.mock import MagicMock, patch

from sandbox.agent_config import _apply
from sandbox.agent_config._compiler import compile_files
from sandbox.agent_config._core import load_default


def _sandbox_with_result(result, code=0):
    process = MagicMock()
    process.stdout.read.return_value = result
    process.wait.return_value = code
    sandbox = MagicMock()
    sandbox.exec.return_value = process
    return sandbox


def test_effects_cover_compiler_paths_once_and_include_new_sandbox():
    paths = [effect.path for effect in _apply.EFFECTS]
    assert len(paths) == len(set(paths))
    assert set(paths) == set(compile_files(load_default()))
    assert {effect.effect for effect in _apply.EFFECTS} == {"new_session", "new_sandbox"}
    assert next(effect for effect in _apply.EFFECTS if effect.path.endswith("t3-defaults.json")).effect == "new_sandbox"
    assert next(effect for effect in _apply.EFFECTS if effect.path.endswith("managed-settings.json")).effect == "new_session"


def test_effect_table_agrees_with_compile_files_when_a_path_is_added():
    with patch.object(_apply._compiler, "compile_files", return_value={"/new/path": "x"}):
        try:
            _apply._validate_effects()
        except ValueError as exc:
            assert "cover every compiled path" in str(exc)
        else:
            raise AssertionError("a new compiler path must require an effect row")


def test_apply_one_reports_files_and_effects_and_runs_one_exec():
    spec = load_default()
    info = {"id": "sb-1", "name": "dev", "profile": "p"}
    sandbox = _sandbox_with_result('{"ok": true, "changed": true, "message": "selected", "applied": ["/etc/codex/config.toml", "writing_model"]}')
    with patch("sandbox.lifecycle.lookup_sandbox", return_value=(sandbox, "p", None)):
        result = _apply._apply_one(info, spec)
    assert result == {
        "sandbox": {"id": "sb-1", "name": "dev", "profile": "p"}, "ok": True,
        "applied": ["/etc/codex/config.toml", "writing_model"],
        "needs_new_session": ["/etc/codex/config.toml"], "needs_relaunch": [],
        "needs_new_sandbox": [], "message": "selected", "_writing_model_changed": True,
    }
    assert sandbox.exec.call_count == 1
    assert "os.execvp(sys.argv[2], sys.argv[2:])" in sandbox.exec.call_args.args[2]
    assert "if not Path(name).is_file()" in sandbox.exec.call_args.args[2]


def test_no_changes_does_not_install_files_but_still_runs_writing_model_patch():
    sandbox = _sandbox_with_result('{"ok": true, "changed": false, "message": "already selected", "applied": []}')
    with patch("sandbox.lifecycle.lookup_sandbox", return_value=(sandbox, "p", None)):
        result = _apply._apply_one({"id": "sb", "running": True}, load_default())
    driver = sandbox.exec.call_args.args[2]
    assert "if changed:" in driver
    assert "if result.get('changed')" in driver
    assert result["applied"] == []


def test_applying_twice_is_idempotent_for_compiled_files():
    installed = {}
    install_counts = []
    sandbox = MagicMock()

    def exec_step(*args, **kwargs):
        files = __import__("json").loads(args[3])
        changed = {path: text for path, text in files.items() if installed.get(path) != text}
        install_counts.append(len(changed))
        installed.update(changed)
        process = MagicMock()
        process.stdout.read.return_value = __import__("json").dumps({
            "ok": True, "changed": False, "message": "already selected", "applied": list(changed),
        })
        process.wait.return_value = 0
        return process

    sandbox.exec.side_effect = exec_step
    with patch("sandbox.lifecycle.lookup_sandbox", return_value=(sandbox, "p", None)):
        first = _apply._apply_one({"id": "sb", "running": True}, load_default())
        second = _apply._apply_one({"id": "sb", "running": True}, load_default())
    assert first["applied"]
    assert second["applied"] == []
    assert install_counts[0] == len(compile_files(load_default()))
    assert install_counts[1] == 0


def test_writing_model_failure_keeps_successfully_applied_files_listed():
    sandbox = _sandbox_with_result('{"ok": false, "changed": false, "message": "Writing Model unavailable", "applied": ["/etc/codex/config.toml"]}')
    with patch("sandbox.lifecycle.lookup_sandbox", return_value=(sandbox, "p", None)):
        result = _apply._apply_one({"id": "sb", "running": True}, load_default())
    assert result["ok"] is False
    assert result["applied"] == ["/etc/codex/config.toml"]
    assert result["needs_new_session"] == ["/etc/codex/config.toml"]


def test_apply_failures_are_isolated_and_timeout_is_reported():
    infos = [{"id": "ok", "running": True}, {"id": "timeout", "running": True}]
    sandbox = _sandbox_with_result('{"ok": true, "changed": false, "message": "ready", "applied": []}')

    def lookup(sandbox_id, profile):
        if sandbox_id == "timeout":
            raise TimeoutError()
        return sandbox, profile, None

    with patch("sandbox.lifecycle.get_sandboxes", return_value=infos), \
         patch("sandbox.lifecycle.lookup_sandbox", side_effect=lookup):
        rows = _apply.apply_to_running(load_default())
    assert rows[0]["ok"] is True
    assert len(rows) == 2
    assert rows[1]["ok"] is False and "TimeoutError" in rows[1]["message"]


def test_customized_default_changed_content_is_applied_without_mutation():
    spec = load_default()
    spec["subagents"]["roles"]["default"]["delegate"]["model"] = "custom-model"
    before = spec["subagents"]["roles"]["default"]["delegate"]["model"]
    sandbox = _sandbox_with_result('{"ok": true, "changed": false, "message": "already selected", "applied": []}')
    with patch("sandbox.lifecycle.lookup_sandbox", return_value=(sandbox, "p", None)):
        _apply._apply_one({"id": "sb", "running": True}, spec)
    assert spec["subagents"]["roles"]["default"]["delegate"]["model"] == before
    args = sandbox.exec.call_args.args
    assert 'custom-model' in args[3]
