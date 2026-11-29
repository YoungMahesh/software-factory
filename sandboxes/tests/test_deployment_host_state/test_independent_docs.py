"""Docs stays available during Factory Backend maintenance, while coordinator upgrades pause all targets."""

import pytest

from sandbox.deployment_host import DeploymentStore


def enabled_store(path):
    store = DeploymentStore(path)
    store.set_enabled(True)
    store.set_submissions(True)
    return store


def test_docs_can_enqueue_and_run_while_factory_backend_is_draining(tmp_path):
    store = enabled_store(tmp_path)
    dashboard = store.enqueue("dashboard", commit="a" * 40)
    assert store.claim("dashboard", dashboard.deploy_id, "dashboard-worker")
    store.close_admission(dashboard.deploy_id)
    docs = store.enqueue("docs", commit="b" * 40)
    assert store.claim("docs", docs.deploy_id, "docs-worker")
    with pytest.raises(RuntimeError):
        store.enqueue("resources", commit="c" * 40)
    assert store.control_status()["maintenance_owner"] == dashboard.deploy_id


def test_docs_still_respects_controller_upgrade_and_global_submission_pause(tmp_path):
    store = enabled_store(tmp_path)
    store.close_admission("deployment-backend-upgrade")
    with pytest.raises(RuntimeError):
        store.enqueue("docs")
    store.open_admission("deployment-backend-upgrade")
    store.set_submissions(False)
    with pytest.raises(RuntimeError, match="paused"):
        store.enqueue("docs")
