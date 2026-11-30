"""Verify named state transitions across independent OS processes sharing one SQLite file."""

from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import sqlite3
from unittest.mock import MagicMock

import pytest

from sandbox.apps import CreateAppPayload, FactoryStateStore, LaunchCoordinator, LaunchRequestRecord, prime_compatibility_key

_SPAWN = multiprocessing.get_context("spawn")


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "factory.db"
    FactoryStateStore(db_path=path)  # create the schema before worker processes race to open it
    return str(path)


@pytest.fixture
def workers():
    """Real spawned OS processes: each opens its own FactoryStateStore on the shared db_path."""
    with ProcessPoolExecutor(max_workers=4, mp_context=_SPAWN) as pool:
        yield pool


def _create_and_claim(db_path, index):
    store = FactoryStateStore(db_path=db_path)
    app, launch = LaunchCoordinator(store=store, env={}).create_and_dispatch(CreateAppPayload(prompt="Same app"))
    execution = store.claim_launch_execution(launch.request_id)
    prime = store.claim_prime(app.app_id, launch.request_id)
    return app, launch, execution, prime.owner_request_id


def _reserve(db_path, request_id):
    return FactoryStateStore(db_path=db_path).reserve_dev_port(
        prime_compatibility_key(None, True, False), "sb-shared", request_id=request_id,
    )


def _claim_and_reserve_port(db_path):
    app, launch, _, _ = _create_and_claim(db_path, 0)
    store = FactoryStateStore(db_path=db_path)
    store.bind_prime_sandbox(app.prime_key, launch.request_id, "sb-shared", "prime", "https://t3.test")
    return app, launch, store.reserve_dev_port(app.prime_key, "sb-shared", request_id=launch.request_id)


def _inspect_after_restart(db_path, prime_key, request_id):
    store = FactoryStateStore(db_path=db_path)
    return (
        store.claim_launch_execution(request_id),
        store.get_prime(prime_key).owner_request_id,
        store.reserve_dev_port(prime_key, "sb-shared", request_id=request_id),
        store.get_prime(prime_key).next_port,
    )


def _age_claim(store, key):
    stale = "2000-01-01T00:00:00+00:00"
    current = store.get_prime(key).model_copy(update={"updated_at": stale})
    with sqlite3.connect(store.db_path) as conn:
        conn.execute(
            "UPDATE primes SET updated_at = ?, data_json = ? WHERE prime_key = ?",
            (stale, current.model_dump_json(), key),
        )


def test_independent_workers_share_one_owner_unique_slugs_and_ports(db_path, workers):
    records = list(workers.map(_create_and_claim, [db_path] * 8, range(8)))
    owners = {owner for _, _, _, owner in records}
    assert len(owners) == 1
    assert len({app.slug for app, _, _, _ in records}) == 8
    assert all(executed for _, _, executed, _ in records)
    store = FactoryStateStore(db_path=db_path)
    owner = owners.pop()
    key = prime_compatibility_key(None, True, False)
    assert store.bind_prime_sandbox(key, owner, "sb-shared", "prime", "https://t3.test")
    store.mark_prime_ready(key, request_id=owner, sandbox_id="sb-shared", sandbox_name="prime",
                           t3_url="https://t3.test", environment_id="env-1")
    request_ids = [launch.request_id for _, launch, _, _ in records]
    ports = list(workers.map(_reserve, [db_path] * 8, request_ids))
    assert sorted(ports) == list(range(3001, 3009))
    # Reservations and execution delivery are idempotent across fresh stores in fresh processes.
    assert list(workers.map(_reserve, [db_path] * 8, request_ids)) == ports
    assert not store.claim_launch_execution(owner)
    assert {a.dev_port for a in store.list_apps()} == set(ports)


def test_takeover_fences_late_owner_and_release_cannot_clobber_successor(db_path, workers):
    first, first_request, _, _ = workers.submit(_create_and_claim, db_path, 0).result()
    second, second_request, _, _ = workers.submit(_create_and_claim, db_path, 1).result()
    store = FactoryStateStore(db_path=db_path)
    key = first.prime_key
    _age_claim(store, key)
    taken = store.claim_prime(second.app_id, second_request.request_id)
    assert taken.owner_request_id == second_request.request_id
    assert not store.bind_prime_sandbox(key, first_request.request_id, "sb-old", "old", "https://old.test")
    store.release_prime_claim(key, first_request.request_id)
    assert store.get_prime(key).owner_request_id == second_request.request_id
    assert store.bind_prime_sandbox(key, second_request.request_id, "sb-new", "new", "https://new.test")
    with pytest.raises(RuntimeError, match="claim was lost"):
        store.mark_prime_ready(key, request_id=first_request.request_id, sandbox_id="sb-old",
                               sandbox_name="old", t3_url="https://old.test", environment_id="env-old")
    store.mark_prime_ready(key, request_id=second_request.request_id, sandbox_id="sb-new",
                           sandbox_name="new", t3_url="https://new.test", environment_id="env-new")
    assert store.get_prime(key).sandbox_id == "sb-new"


def test_published_prime_survives_owner_failure_before_sibling_attachment(db_path, workers):
    app, launch, _, _ = workers.submit(_create_and_claim, db_path, 0).result()
    store = FactoryStateStore(db_path=db_path)
    store.bind_prime_sandbox(app.prime_key, launch.request_id, "sb-shared", "prime", "https://t3.test")
    store.mark_prime_ready(app.prime_key, request_id=launch.request_id, sandbox_id="sb-shared",
                           sandbox_name="prime", t3_url="https://t3.test", environment_id="env-1")
    store.delete_app(app.app_id)
    result, terminate = store.fail_launch_request(
        app, launch, current_step="starting_thread", sandbox_id="sb-shared", t3_url="https://t3.test",
        prime_key=app.prime_key, error="deleted",
    )
    assert not terminate
    assert result.app is None
    assert store.get_prime(app.prime_key).status == "ready"


def test_private_provisioning_failure_releases_only_its_own_container(db_path, workers):
    app, launch, _, _ = workers.submit(_create_and_claim, db_path, 0).result()
    store = FactoryStateStore(db_path=db_path)
    store.bind_prime_sandbox(app.prime_key, launch.request_id, "sb-private", "prime", "https://t3.test")
    _, terminate = store.fail_launch_request(
        app, launch, current_step="launching_sandbox", sandbox_id="sb-private", t3_url="https://t3.test",
        prime_key=app.prime_key, error="failed",
    )
    assert terminate
    assert store.get_prime(app.prime_key).status == "failed"


def test_commit_failure_rolls_back_the_whole_transition(tmp_path):
    store = FactoryStateStore(root_dir=tmp_path)
    store._before_commit = lambda: (_ for _ in ()).throw(RuntimeError("sqlite commit failed"))
    with pytest.raises(RuntimeError, match="sqlite commit failed"):
        store.create_issue_draft({"repo": "org/app", "raw_text": "hello"})
    assert store.list_issue_drafts() == []


def test_full_launch_and_duplicate_delivery_is_inert(tmp_path):
    from .test_prime_sandbox import _MultiAppFakeSandbox
    from sandbox.core import LaunchResponse

    sb = _MultiAppFakeSandbox()
    launch_fn = MagicMock(return_value=(sb, LaunchResponse(
        sandbox_id=sb.object_id, app_name="prime", sandbox_name="prime", t3_url="https://t3.test",
    )))
    coordinator = LaunchCoordinator(
        store=FactoryStateStore(root_dir=tmp_path), env={}, launch_fn=launch_fn,
        sandbox_from_id_fn=lambda *args, **kwargs: sb,
    )
    _, request = coordinator.create_and_dispatch(CreateAppPayload(prompt="Test remote state"))
    response = coordinator.execute_launch_request(request.request_id)
    assert response.request.status == "ready"
    assert response.app.dev_port == 3001
    repeated = coordinator.execute_launch_request(request.request_id)
    assert repeated.request.status == "ready"
    assert launch_fn.call_count == 1


def test_corrupt_prime_record_cannot_be_replaced_by_a_new_owner(tmp_path):
    store = FactoryStateStore(root_dir=tmp_path)
    app, launch = LaunchCoordinator(store=store, env={}).create_and_dispatch(CreateAppPayload(prompt="State corruption"))
    with sqlite3.connect(store.db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO primes (prime_key, status, sandbox_id, owner_request_id, updated_at, data_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (app.prime_key, "ready", None, None, "2026-01-01T00:00:00+00:00", "{corrupt"),
        )
    with pytest.raises(RuntimeError, match="Failed parsing factory state"):
        store.claim_prime(app.app_id, launch.request_id)
    with sqlite3.connect(store.db_path) as conn:
        raw = conn.execute("SELECT data_json FROM primes WHERE prime_key = ?", (app.prime_key,)).fetchone()[0]
    assert raw == "{corrupt"


def test_new_process_retains_claims_and_reservations_of_an_exited_one(db_path):
    with ProcessPoolExecutor(max_workers=1, mp_context=_SPAWN) as first:
        app, launch, port = first.submit(_claim_and_reserve_port, db_path).result()
    assert port == 3001
    with ProcessPoolExecutor(max_workers=1, mp_context=_SPAWN) as second:
        outcome = second.submit(_inspect_after_restart, db_path, app.prime_key, launch.request_id).result()
    assert outcome == (False, launch.request_id, 3001, 3002)


def test_superseded_launch_cannot_publish_progress_or_completion(db_path, workers):
    app, launch, _, _ = workers.submit(_create_and_claim, db_path, 0).result()
    store = FactoryStateStore(db_path=db_path)
    store.create_app_and_launch(app.model_copy(update={"latest_request_id": "req-replacement"}),
                                LaunchRequestRecord(request_id="req-replacement", app_id=app.app_id))
    with pytest.raises(RuntimeError, match="superseded"):
        store.record_launch_stage(launch.request_id, "starting_thread", "Late progress")
    with pytest.raises(RuntimeError, match="superseded"):
        store.complete_launch_request(app.app_id, launch.request_id, {}, "https://old.test", "2999-01-01T00:00:00Z")
    assert store.get_app(app.app_id).latest_request_id == "req-replacement"
    assert store.get_launch("req-replacement").status == "queued"


def test_late_private_owner_can_clean_up_its_container_after_takeover(db_path, workers):
    app, launch, _, _ = workers.submit(_create_and_claim, db_path, 0).result()
    store = FactoryStateStore(db_path=db_path)
    assert store.bind_prime_sandbox(app.prime_key, launch.request_id, "sb-old", "old", "https://old.test")
    successor, successor_request, _, _ = workers.submit(_create_and_claim, db_path, 1).result()
    _age_claim(store, app.prime_key)
    store.claim_prime(successor.app_id, successor_request.request_id)
    _, terminate = store.fail_launch_request(
        app, launch, current_step="launching_sandbox", sandbox_id="sb-old", t3_url="https://old.test",
        prime_key=app.prime_key, error="lost ownership",
    )
    assert terminate
    assert store.get_prime(app.prime_key).owner_request_id == successor_request.request_id


def test_published_container_stays_protected_after_prime_record_replacement(db_path, workers):
    app, launch, _, _ = workers.submit(_create_and_claim, db_path, 0).result()
    store = FactoryStateStore(db_path=db_path)
    store.bind_prime_sandbox(app.prime_key, launch.request_id, "sb-old", "old", "https://old.test")
    store.mark_prime_ready(app.prime_key, request_id=launch.request_id, sandbox_id="sb-old",
                           sandbox_name="old", t3_url="https://old.test", environment_id="env-old")
    store.mark_prime_stopped("sb-old")
    successor, successor_request, _, _ = workers.submit(_create_and_claim, db_path, 1).result()
    # Supersede the owner app to force non-preserving failure disposition.
    store.create_app_and_launch(app.model_copy(update={"latest_request_id": "req-new"}),
                                LaunchRequestRecord(request_id="req-new", app_id=app.app_id))
    _, terminate = store.fail_launch_request(
        app, launch, current_step="starting_thread", sandbox_id="sb-old", t3_url="https://old.test",
        prime_key=app.prime_key, error="superseded",
    )
    assert not terminate
    assert store.get_prime(app.prime_key).owner_request_id == successor_request.request_id
