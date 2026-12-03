"""The headless host-key policy: the deployment workers keep today's SSH command; every entry point selects it once."""

import runpy
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from host_key_support import FakeStore, HOST, known_hosts_line
from sandbox import host_key
from sandbox._infra_helpers import VpsSshConfig, build_ssh_cmd
from sandbox.host_key import _policy, _store
from sandbox.host_key._known_hosts import known_hosts_path

REAL_OPEN_STORE = _store.open_store
CONFIG = VpsSshConfig(host=HOST, key_path=Path("/k"), user="admin", port=2222)
OLD_ARGV = ["ssh", "-p", "2222", "-i", "/k", f"admin@{HOST}"]  # exactly what build_ssh_cmd returned before pinning


def test_the_default_policy_is_strict():
    assert not host_key.is_headless()


def test_headless_returns_the_pre_pinning_argv_without_touching_the_store_or_the_local_file(monkeypatch):
    # conftest's open_store raises if reached; nothing is pinned anywhere
    host_key.use_headless_policy()
    assert build_ssh_cmd(CONFIG) == OLD_ARGV
    assert build_ssh_cmd(CONFIG, "uptime") == [*OLD_ARGV, "uptime"]
    assert not known_hosts_path().exists() and not known_hosts_path().parent.exists()


def test_headless_keeps_the_remote_lock_wrapping(monkeypatch):
    monkeypatch.setenv("FACTORY_DEPLOYMENT_REMOTE_LOCK", "try")
    host_key.use_headless_policy()
    cmd = build_ssh_cmd(CONFIG, "true")
    assert cmd[:6] == OLD_ARGV and cmd[6].startswith("flock -x -n ")


def test_headless_does_not_raise_when_nothing_is_pinned():
    host_key.use_headless_policy()
    build_ssh_cmd(CONFIG, "true")  # would raise HostKeyNotPinned/StoreUnreachable under the strict policy


def test_strict_still_refuses_when_nothing_is_pinned(monkeypatch):
    monkeypatch.setattr(_store, "open_store", lambda: FakeStore(None))
    with pytest.raises(host_key.HostKeyNotPinned):
        build_ssh_cmd(CONFIG, "true")


def test_headless_does_not_explain_ssh_failures_with_pin_advice():
    host_key.use_headless_policy()
    assert host_key.explain_ssh_failure("REMOTE HOST IDENTIFICATION HAS CHANGED", HOST, 2222) is None


def test_the_headless_choice_is_process_wide_not_per_call():
    host_key.use_headless_policy()
    assert _policy.is_headless() and build_ssh_cmd(CONFIG) == OLD_ARGV and build_ssh_cmd(CONFIG, "x") == [*OLD_ARGV, "x"]


# --- every headless entry point selects it -------------------------------------------------------------------------

def test_the_deployment_worker_selects_headless(monkeypatch):
    from sandbox.deployment_host import _worker

    monkeypatch.setattr(sys, "argv", ["worker", "--kind", "dashboard"])
    ran = Mock()
    monkeypatch.setattr(_worker, "run", lambda kind: ran(kind, host_key.is_headless()))
    _worker.main()
    ran.assert_called_once_with("dashboard", True)  # already headless when the loop starts


def test_the_deployment_api_selects_headless(monkeypatch):
    import uvicorn

    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: seen.setdefault("headless", host_key.is_headless()))
    runpy.run_module("sandbox.deployment_host._server", run_name="__main__")
    assert seen == {"headless": True}


def test_the_recovery_tool_selects_headless(monkeypatch):
    from sandbox.deployment_host import _recovery

    store = Mock()
    store.list_jobs.return_value = []
    monkeypatch.setattr(_recovery, "DeploymentStore", lambda: store)
    assert _recovery.main(["list"]) == 0
    assert host_key.is_headless()


@pytest.mark.parametrize("function, target", [
    ("run_dashboard_deploy", "execute"),
    ("run_resources_deploy", "execute_resources_deploy"),
])
def test_the_modal_deploy_functions_select_headless(function, target, monkeypatch):
    import importlib

    from sandbox.deployments._configuration import encode_configuration

    encoded = encode_configuration({"MODAL_TOKEN_ID": "test-id", "MODAL_TOKEN_SECRET": "test-secret"})
    with patch("sandbox.deployments._configuration.bootstrap_configuration", return_value=encoded):
        module = importlib.import_module("sandbox.deployment_function")
    seen = {}

    def fake(*args, **kwargs):
        seen["headless"] = host_key.is_headless()
        return Mock(model_dump=lambda: {})

    monkeypatch.setattr(module, target, fake)
    monkeypatch.setattr(module, "_store", lambda: Mock())
    getattr(module, function).local("deploy-1")
    assert seen == {"headless": True}


def test_operator_cli_entry_points_do_not_select_headless():
    """The pin command, the credentials check and the operator `deployment` CLI stay strict."""
    import inspect

    from sandbox.deployment_cli import _infra
    from sandbox.host_key import _doctor, _pin_cli

    for module in (_pin_cli, _doctor, _infra):
        assert "use_headless_policy" not in inspect.getsource(module)


def test_a_key_pinned_for_another_port_is_named_in_the_message(monkeypatch):
    monkeypatch.setattr(_store, "open_store", lambda: FakeStore(known_hosts_line(HOST, "ssh-ed25519", 1) + "\n"))
    with pytest.raises(host_key.HostKeyNotPinned) as raised:
        host_key.ensure_known_hosts(CONFIG)
    message = str(raised.value)
    assert f"checked host {HOST}, port 2222" in message and "port 22," in message and "per host and port" in message


def test_an_unconfigured_store_names_the_settings_to_set(monkeypatch):
    monkeypatch.setattr("sandbox.host_key._store.resolve_gh_token", lambda extra=None: None)
    monkeypatch.setattr("sandbox.host_key._store.resolve_gh_org", lambda extra=None: None)
    with pytest.raises(_store.StoreNotConfigured) as raised:
        REAL_OPEN_STORE()  # the real function, captured before the autouse fixture replaced it
    assert "GH_TOKEN" in str(raised.value) and "GH_ORG_NAME" in str(raised.value) and ".env" in str(raised.value)
