"""The commands are reachable from the CLI, and `projects verify` stops early when the Factory Host key is not pinned."""

import sys

import pytest

from host_key_support import FakeStore, HOST, known_hosts_line
from sandbox.host_key import _store
from sandbox.projects._verify_cli import check_deploy_environment
from sandbox.projects._verify_report import VerifyFailure


@pytest.mark.parametrize("group, module, attribute", [
    ("host", "sandbox.host_key._pin_cli", "main"),
    ("doctor", "sandbox.host_key._doctor", "main"),
])
def test_modal_sandbox_dispatches_host_and_doctor(monkeypatch, group, module, attribute):
    import importlib

    from sandbox import main as cli_main

    seen = {}
    monkeypatch.setattr(importlib.import_module(module), attribute, lambda argv: seen.setdefault("argv", argv) and 7)
    monkeypatch.setattr(sys, "argv", ["modal-sandbox", group, "something"])
    with pytest.raises(SystemExit) as raised:
        cli_main.main()
    assert raised.value.code == 7 and seen["argv"] == ["something"]


def test_help_lists_the_new_commands(capsys):
    from sandbox.cli import create_parser

    help_text = create_parser().format_help()
    assert "modal-sandbox host pin" in help_text and "modal-sandbox doctor credentials" in help_text


@pytest.fixture
def deploy_root(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_text("not-a-real-key\n")
    key.chmod(0o600)
    (tmp_path / ".env").write_text(f"RESOURCE_PLANE_SSH_HOST={HOST}\nRESOURCE_PLANE_SSH_KEY={key}\nAPPS_BASE_DOMAIN=apps.example.test\n")
    for name in ("RESOURCE_PLANE_SSH_HOST", "RESOURCE_PLANE_SSH_KEY", "RESOURCE_PLANE_SSH_PRIVATE_KEY", "RESOURCE_PLANE_SSH_PORT",
                 "APPS_BASE_DOMAIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("sandbox.projects._verify_cli.resolve_factory_credentials", lambda **kwargs: None)
    return tmp_path


def test_verify_preflight_stops_before_the_gate_when_the_key_is_not_pinned(deploy_root, monkeypatch):
    monkeypatch.setattr(_store, "open_store", lambda: FakeStore(None))
    with pytest.raises(VerifyFailure) as raised:
        check_deploy_environment({}, deploy_root)
    assert raised.value.stage == "preflight" and "modal-sandbox host pin" in str(raised.value)


def test_verify_preflight_passes_when_the_key_is_pinned(deploy_root, monkeypatch):
    monkeypatch.setattr(_store, "open_store", lambda: FakeStore(known_hosts_line(HOST, "ssh-ed25519", 1) + "\n"))
    check_deploy_environment({}, deploy_root)
