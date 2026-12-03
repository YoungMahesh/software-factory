from datetime import datetime, timezone

from sandbox.apps import FactoryStateStore
from sandbox.automations import AutomationStore, Readiness, Task
from sandbox.automations import AutomationService
from sandbox.apps._github_repos import CachedGitHubRepo, RepositoryCatalogCache
from sandbox.automation_runtime._checks import RuntimeCheckQueue
from sandbox.automation_runtime._worker import AutomationWorker


class FakeExecutor:
    def __init__(self):
        self.checked = []
        self.executed = []
        self.recovered = []

    def check(self, task):
        self.checked.append((task.id, task.revision))
        return {"readiness": {"ready": True, "detail": "all tools present", "checks": []},
                "image_digest": f"sha256:{task.revision}"}

    def execute(self, task, run, *, fence):
        self.executed.append((task.id, run.id, fence))
        return {"status": "completed", "finished_at": datetime.now(timezone.utc).isoformat(), "summary": "done"}

    def recover(self, task, run, *, fence):
        self.recovered.append((task.id, run.id, fence))
        return {"status": "interrupted", "finished_at": datetime.now(timezone.utc).isoformat(),
                "error": "Runtime container was lost"}


def _task():
    return Task(id="task", name="Nightly", repo="acme/widgets")


def _worker(tmp_path):
    factory = FactoryStateStore(db_path=tmp_path / "factory.db")
    store = AutomationStore(factory.db_path)
    executor = FakeExecutor()
    return factory, store, executor, AutomationWorker(factory, store, executor)


def test_revision_scoped_check_queue_never_pins_stale_digest(tmp_path):
    factory, store, executor, worker = _worker(tmp_path)
    task = store.create_task(_task())
    queue = RuntimeCheckQueue(factory.db_path)
    queue.enqueue(task)
    edited = store.save_task(task.model_copy(update={"name": "Edited"}), expected_revision=1)
    assert queue.enqueue(edited)["readiness"]["ready"] is False

    assert worker._process_check()
    assert store.get_task(task.id).revision == 2
    assert store.get_task(task.id).image_digest is None
    assert worker._process_check()
    checked = store.get_task(task.id)
    assert checked.revision == 2 and checked.image_digest == "sha256:2"
    assert executor.checked == [(task.id, 2)]


def test_worker_claims_one_run_executes_and_releases_fenced_lease(tmp_path):
    _factory, store, executor, worker = _worker(tmp_path)
    task = store.create_task(_task().model_copy(update={
        "readiness": Readiness(ready=True, detail="checked"),
        "image_digest": "sha256:abc",
    }))
    run = store.create_run(task, "manual")
    assert worker.run_once(datetime.now(timezone.utc))
    completed = store.get_run(run.id)
    assert completed.status == "completed"
    assert executor.executed == [(task.id, run.id, 1)]
    assert store.claim_host_lease("different-run", "other", datetime.now(timezone.utc).timestamp()) is not None


def test_worker_queries_all_queued_runs_and_claims_oldest_first(tmp_path):
    _factory, store, executor, worker = _worker(tmp_path)
    task = store.create_task(_task())
    runs = [store.create_run(task, "manual") for _ in range(305)]

    assert worker._process_run(datetime.now(timezone.utc))

    assert executor.executed[0][1] == runs[0].id


def test_restart_recovery_uses_new_fence_and_preserves_lost_run(tmp_path):
    _factory, store, executor, worker = _worker(tmp_path)
    task = store.create_task(_task())
    run = store.create_run(task, "manual")
    claimed = store.claim_worker_run(run.id, "old-worker", datetime.now(timezone.utc))
    assert claimed

    worker.recover_active()

    recovered = store.get_run(run.id)
    assert recovered.status == "interrupted"
    assert executor.recovered == [(task.id, run.id, 2)]


def test_backend_mount_keeps_scoped_registration_auth_and_host_signins_basic(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from sandbox import web

    monkeypatch.setenv("WEB_UI_USERNAME", "dashboard")
    monkeypatch.setenv("WEB_UI_PASSWORD", "secret")
    store = AutomationStore(tmp_path / "factory.db")
    catalog = RepositoryCatalogCache(org="acme", repos=[CachedGitHubRepo(
        full_name="acme/widgets", name="widgets", owner="acme", default_branch="main")])
    service = AutomationService(store, repo_catalog=catalog, allowed_org="acme")
    monkeypatch.setattr(web, "_automation_service", lambda: service)
    client = TestClient(web.create_app())

    scoped = client.post("/api/automations", json={"name": "Nightly", "repo": "widgets"}, headers={
        "X-Automation-Credential-Id": "bad", "X-Automation-Credential": "bad",
    })
    assert scoped.status_code == 403
    assert client.get("/api/host-sign-ins").status_code == 401

