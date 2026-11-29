"""Cross-kind lock grouping remains consistent across workers and recovery."""

import pytest
import subprocess
import time
from pathlib import Path

from sandbox.deployment_host._locks import target_group, target_lock
from sandbox._infra_helpers import VpsSshConfig, build_ssh_cmd


def test_dashboard_and_resources_share_lock(tmp_path):
    with target_lock("dashboard", tmp_path, blocking=False):
        with pytest.raises(BlockingIOError):
            with target_lock("resources", tmp_path, blocking=False):
                pass


def test_docs_has_independent_lock(tmp_path):
    with target_lock("dashboard", tmp_path, blocking=False):
        with target_lock("docs", tmp_path, blocking=False):
            assert target_group("docs") == "docs"


def _remote_shell(command, lock_path, mode):
    cfg = VpsSshConfig(host="example.invalid", key_path=Path("/tmp/key"))
    return build_ssh_cmd(cfg, command)[-1]


def test_ssh_lock_wrapper_is_valid_shell_and_enforces_contention(tmp_path, monkeypatch):
    lock = tmp_path / "remote lock"
    monkeypatch.setenv("FACTORY_DEPLOYMENT_REMOTE_LOCK", "exclusive")
    monkeypatch.setenv("FACTORY_DEPLOYMENT_REMOTE_LOCK_PATH", str(lock))
    command = _remote_shell("printf ready", lock, "exclusive")
    result = subprocess.run(["sh", "-c", command], capture_output=True, text=True)
    assert result.returncode == 0
    assert result.stdout == "ready"

    first = subprocess.Popen(["sh", "-c", _remote_shell("sleep 0.5", lock, "exclusive")])
    time.sleep(0.1)
    monkeypatch.setenv("FACTORY_DEPLOYMENT_REMOTE_LOCK", "try")
    contender = subprocess.run(
        ["sh", "-c", _remote_shell("true", lock, "try")], capture_output=True, text=True
    )
    assert contender.returncode != 0
    first.wait(timeout=3)
    assert subprocess.run(["flock", "-n", str(lock), "true"], check=False).returncode == 0


def test_remote_lock_survives_ssh_parent_exit_while_child_runs(tmp_path, monkeypatch):
    lock = tmp_path / "remote.lock"
    monkeypatch.setenv("FACTORY_DEPLOYMENT_REMOTE_LOCK", "exclusive")
    monkeypatch.setenv("FACTORY_DEPLOYMENT_REMOTE_LOCK_PATH", str(lock))
    owner = subprocess.Popen(["sh", "-c", _remote_shell("sleep 0.7 & wait", lock, "exclusive")])
    time.sleep(0.1)
    owner.kill()
    owner.wait(timeout=2)
    probe = subprocess.run(["flock", "-n", str(lock), "true"], check=False)
    assert probe.returncode != 0
    time.sleep(0.8)
    assert subprocess.run(["flock", "-n", str(lock), "true"], check=False).returncode == 0
