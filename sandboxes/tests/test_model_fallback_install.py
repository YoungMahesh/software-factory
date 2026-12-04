"""Hot installation must preserve T3, scope files, and reject snapshot-owner mismatches."""
import io
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

from sandbox.model_fallback._runtime import ASSETS, _INSTALL
from sandbox.model_fallback import Policy
from sandbox.apps import FactoryStateStore
from sandbox.settings_transfer import SettingsTransfer


def test_hot_install_writes_only_runtime_files_and_starts_a_separate_supervisor(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MODAL_SANDBOX_ID", "sb-existing")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    files = {name: (ASSETS / name).read_text() for name in ("__init__.py", "policy.py", "state.py", "worker.py", "bridge.mjs")}
    enrollment = {"thread_id": "thread", "origin": {"instanceId": "codex", "model": "primary"}, "sequence": []}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({
        "owner": "sb-existing", "files": files, "version": "version-one", "enrollment": enrollment,
    })))
    run = Mock(return_value=Mock(returncode=0, stdout='{"enabled":false}'))
    popen = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", popen)
    exec(compile(_INSTALL, "hot-install", "exec"), {})
    root = tmp_path / ".local/share/software-factory/fallback-runtime"
    for name, source in files.items():
        assert (root / "model_fallback" / name).read_text() == source
    assert not (tmp_path / ".t3").exists(), "Installation must not replace or restart T3"
    assert run.call_args.args[0][-2:] == ["configure", "sb-existing"]
    assert json.loads(run.call_args.kwargs["input"]) == enrollment
    assert popen.call_args.args[0][-2:] == ["supervise", "sb-existing"]
    assert popen.call_args.kwargs["start_new_session"] is True
    assert json.loads(capsys.readouterr().out) == {"enabled": False}


def test_snapshot_owner_mismatch_is_rejected_before_writing_files(tmp_path, monkeypatch):
    monkeypatch.setenv("MODAL_SANDBOX_ID", "sb-new")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"owner": "sb-source"})))
    with pytest.raises(RuntimeError, match="identity changed"):
        exec(compile(_INSTALL, "hot-install", "exec"), {})
    assert not (tmp_path / ".local").exists()


def test_policy_export_import_excludes_enrollments_and_keeps_signins_as_references(tmp_path):
    source = FactoryStateStore(root_dir=tmp_path / "source")
    policy = Policy.model_validate({"enabled": True, "rules": [{"provider": "codex", "model": "primary", "sequence": [
        {"provider": "codex", "instance_id": "codex-a", "model": "secondary", "options": {"reasoningEffort": "high"}}]}]})
    source.save_fallback_policy(policy)
    document = SettingsTransfer(source).export()
    spec = document["sections"]["orchestration_spec"]
    assert spec["customized"]["fallback"] == policy.model_dump()
    assert "enrollments" not in spec
    assert "sign_ins" not in document["sections"]
    destination = FactoryStateStore(root_dir=tmp_path / "destination")
    preview = SettingsTransfer(destination).preview(document)
    fallback_section = next(s for s in preview["sections"] if s["id"] == "orchestration_spec")
    fallback_field = next(f for f in fallback_section["fields"] if f["key"] == "fallback")
    assert fallback_field["current"] == "following"
    assert fallback_field["incoming"] == "customized"
    result = SettingsTransfer(destination).apply(document, ["orchestration_spec"])
    assert result["sections"][0]["outcome"] == "applied"
    assert destination.get_fallback_policy() == policy
