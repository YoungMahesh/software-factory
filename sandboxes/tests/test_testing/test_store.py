from sandbox.testing import TestRunStore
from sandbox.factory_db import FactoryDatabase


def test_create_claim_heartbeat_finish_and_reconcile(tmp_path):
    clock = [100.0]
    store = TestRunStore(FactoryDatabase(tmp_path / "factory.db"), clock=lambda: clock[0])
    run, conflict = store.create("automations", "live-issues", "request_123")
    assert run["status"] == "queued" and conflict == "created"
    same, _ = store.create("automations", "live-issues", "request_123")
    assert same["id"] == run["id"]
    assert store.create("automations", "live-issues", "request_456")[0]["conflict"]["id"] == run["id"]
    claimed = store.claim("worker", 10, "image:v1")
    assert claimed["status"] == "running"
    assert store.heartbeat(run["id"], "worker", {"stage":"prepare","stages":[]}) == {"cancel_requested":False}
    clock[0] = 200
    assert store.get(run["id"])["status"] == "interrupted"


def test_only_one_queued_run_can_be_claimed_and_pass_requires_evidence(tmp_path):
    store = TestRunStore(FactoryDatabase(tmp_path / "factory.db"))
    first, _ = store.create("automations", "live-issues", "request_101")
    store.create("automations", "live-issues", "request_102")
    claimed = store.claim("worker", 60, "runner:abc")
    assert claimed["id"] == first["id"]
    assert store.claim("second-worker", 60, "runner:def") is None
    assert store.finish(first["id"], "wrong-worker", {"outcome":"failed"}) is None
    try:
        store.finish(first["id"], "worker", {"outcome":"passed", "report":{"stages":[{"id":"prepare", "status":"passed"}]}, "artifacts":[]}, ("prepare",), ("video.mp4",))
    except ValueError as exc:
        assert "required stages and artifacts" in str(exc)
    else:
        raise AssertionError("A passed run without video must be rejected")
    finished = store.finish(first["id"], "worker", {"outcome":"passed", "report":{"stages":[{"id":"prepare", "status":"passed"}]}, "artifacts":["video.mp4"]}, ("prepare",), ("video.mp4",))
    assert finished["status"] == "passed" and finished["active_slot"] is None
    assert store.finish(first["id"], "worker", {"outcome":"failed"}) is None


def test_queued_cancel_releases_active_slot(tmp_path):
    store = TestRunStore(FactoryDatabase(tmp_path / "factory.db"))
    run, _ = store.create("automations", "live-issues", "request_201")
    assert store.cancel(run["id"])["status"] == "cancelled"
    next_run, disposition = store.create("automations", "live-issues", "request_202")
    assert next_run["status"] == "queued" and disposition == "created"
