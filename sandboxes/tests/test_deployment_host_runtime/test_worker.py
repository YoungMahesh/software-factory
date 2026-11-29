"""A configuration failure before execution becomes a durable failure, not a tight retry loop."""

from sandbox.deployment_host import DeploymentStore
from sandbox.deployment_host import _worker


def test_worker_persists_preexecution_failure_without_logging_credentials(monkeypatch, tmp_path, caplog):
    store = DeploymentStore(tmp_path)
    store.set_enabled(True)
    store.set_submissions(True)
    job = store.enqueue("docs", commit="a" * 40)
    monkeypatch.setenv("FACTORY_DEPLOYMENT_DIR", str(tmp_path))
    stopped = []
    calls = []
    def fail(*args):
        calls.append(args)
        raise ValueError("configuration contains private-token-value")
    monkeypatch.setattr(_worker, "execute_job", fail)
    monkeypatch.setattr(_worker.time, "sleep", lambda duration: stopped.append(True))
    _worker.run("docs", store=store, stop=lambda: bool(stopped))
    assert len(calls) == 1
    failed = store.get("docs", job.deploy_id)
    assert failed.status == "failed"
    assert "private-token-value" not in failed.error
    assert "private-token-value" not in caplog.text
