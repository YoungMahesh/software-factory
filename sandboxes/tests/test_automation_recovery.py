"""Regression checks at runtime recovery and credential/publication boundaries."""
from pathlib import Path
from types import SimpleNamespace
import json
import subprocess

import pytest

from sandbox.automation_runtime._execute import RuntimeExecutor
from sandbox.automation_runtime._state import copy_resume, final_response, load_meta, save_meta
from sandbox.host_signins import HostSignIns, HostSignInStore


def test_controller_checkpoint_cannot_be_replaced_by_guest_state(tmp_path):
    container = SimpleNamespace(directory=tmp_path, state=tmp_path / "state")
    container.state.mkdir()
    save_meta(container, {"base_commit": "trusted"})
    (container.state / "executor.json").write_text('{"base_commit":"guest-controlled"}')
    assert load_meta(container)["base_commit"] == "trusted"
    assert (tmp_path / "executor.json").stat().st_mode & 0o777 == 0o600


def test_resume_copies_portable_work_without_provider_tokens_or_thread_identity(tmp_path):
    source = tmp_path / "automations" / "runs" / "old"
    (source / "state").mkdir(parents=True)
    (source / "state" / "rpc-client-token").write_text("old-session-secret")
    (source / "workspace").mkdir()
    (source / "workspace" / "edit.txt").write_text("preserved work")
    (source / "executor.json").write_text(json.dumps({"base_commit": "baseline", "thread_id": "old-thread", "attempts": []}))
    destination = tmp_path / "new"
    container = SimpleNamespace(directory=destination, workspace=destination / "workspace", state=destination / "state")
    container.workspace.mkdir(parents=True)
    container.state.mkdir()
    copy_resume(tmp_path, SimpleNamespace(resume_of="old"), container)
    assert (container.workspace / "edit.txt").read_text() == "preserved work"
    assert not (container.state / "rpc-client-token").exists()
    assert load_meta(container) == {"base_commit": "baseline", "attempts": [], "attempt_start": 0}


def test_final_decision_comes_from_assistant_and_accepts_nested_json():
    projection = {"turnItems": [
        {"runId": "attempt", "type": "user_message", "text": '{"decision":"implement"}'},
        {"runId": "attempt", "type": "assistant_message", "text": '```json\n{"decision":"no_change","summary":"Review {nested} context"}\n```'},
    ]}
    assert final_response(projection, "attempt")["decision"] == "no_change"
    assert final_response(projection, "other") == {}


def test_failed_stop_neither_saves_nor_releases_credentials():
    calls = []
    def stop():
        raise RuntimeError("Docker stop failed")
    credentials = SimpleNamespace(save=lambda: calls.append("save"), retain_reservations=lambda: calls.append("retain"))
    with pytest.raises(RuntimeError):
        RuntimeExecutor.__new__(RuntimeExecutor)._quiesce(SimpleNamespace(stop=stop), credentials)
    assert calls == ["retain"]


def test_failed_stop_reservation_survives_context_close_and_expiry(tmp_path, monkeypatch):
    store = HostSignInStore(str(tmp_path / "factory.db"))
    row = store.create("codex", "Primary")
    key = row["id"]
    # Seed a signed-in fixture through the same fenced store operation used by login.
    attempt = store.begin_attempt(key)
    store.publish_login(key, attempt["id"], {"auth.json": b'{"tokens":{"access_token":"offline","refresh_token":"offline"}}'}, None)
    service = HostSignIns(store)
    with service.reserve(key, "original-run", 1) as lease:
        lease.release_allowed = False
        store.hold_reserved(key, lease.token)
    monkeypatch.setattr("sandbox.host_signins._store.time.time", lambda: 10**12)
    with pytest.raises(RuntimeError, match="reserved"):
        with service.reserve(key, "another-run"):
            pass
    with service.reserve(key, "original-run") as recovered:
        assert recovered.reattached
    assert not store.get(key)["busy"]


def test_uncertain_resume_does_not_accept_another_runs_open_pr():
    value = RuntimeExecutor.__new__(RuntimeExecutor)
    original = SimpleNamespace(id="old-run")
    value.store = SimpleNamespace(get_run=lambda _: original,
        get_receipt=lambda _: {"state": "pr_intent"}, get_run_snapshot=lambda _: object())
    value.factory_store = object()
    value.github_factory = lambda *_: SimpleNamespace(reconcile_publication=lambda run: None,
        open_pr_guard=lambda task: pytest.fail("Task-wide guard cannot reconcile an exact run"))
    value._finish = lambda run, fence, status, **kwargs: {"status": status}
    assert value._reconcile_original(SimpleNamespace(resume_of="old-run"), 1)["status"] == "needs_verification"


def test_push_intent_resume_with_no_pr_returns_none_to_allow_retry():
    value = RuntimeExecutor.__new__(RuntimeExecutor)
    original = SimpleNamespace(id="old-run")
    value.store = SimpleNamespace(get_run=lambda _: original, get_receipt=lambda _: {"state": "push_intent"})
    value.factory_store = object()
    value.github_factory = lambda *_: SimpleNamespace(reconcile_publication=lambda run: None)
    assert value._reconcile_original(SimpleNamespace(resume_of="old-run"), 1) is None


def test_bundle_includes_changes_already_committed_by_agent(tmp_path):
    workspace, output = tmp_path / "workspace", tmp_path / "output"
    workspace.mkdir(); output.mkdir()
    def git(*args):
        return subprocess.run(["git", "-C", str(workspace), *args], check=True, text=True, capture_output=True).stdout.strip()
    git("init")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-m", "Base")
    base = git("rev-parse", "HEAD")
    (workspace / "change.txt").write_text("committed improvement")
    git("add", "change.txt")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "Agent commit")
    def stage(image, argv, **kwargs):
        script = argv[-1].replace("/workspace", str(workspace)).replace("/output", str(output))
        return subprocess.run(["/bin/sh", "-c", script], text=True, capture_output=True)
    value = RuntimeExecutor.__new__(RuntimeExecutor)
    value._remaining = lambda _: 30
    value._check = lambda *_: None
    bundle = value._bundle(SimpleNamespace(stage=stage, output=output), "image", object(), 1, base)
    assert bundle == output / "result.bundle" and bundle.is_file()
