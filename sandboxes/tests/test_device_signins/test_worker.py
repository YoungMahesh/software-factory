"""Worker lifecycle and its no-new-flow reconciliation boundary."""

from sandbox.apps import FactoryStateStore
from sandbox.device_signins import _service, _store
from sandbox.device_signins._models import DeviceRecord
from sandbox.device_signins._worker import DeviceWorker
from sandbox.device_signins._worker import start_worker
import threading
import time


def test_worker_observes_only_enrolled_live_records_and_never_starts_or_revives_removed(tmp_path, monkeypatch):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    live = DeviceRecord(id="live", environment_id="env-a", name="A", status="waiting_for_approval",
                        account_user_id="acct")
    removed = DeviceRecord(id="gone", environment_id="env-b", name="B", status="removed",
                           account_user_id="acct")
    _store.modify(store, lambda state: (state.devices.extend([live, removed]) or state))
    refreshed = []
    monkeypatch.setattr(_service, "refresh", lambda state, device_id, *_args: refreshed.append(device_id))
    DeviceWorker(store).step()
    assert refreshed == ["live"]
    assert [row.status for row in _store.read(store).devices] == ["waiting_for_approval", "removed"]


def test_started_worker_stops_cleanly_on_server_lifespan_shutdown(tmp_path, monkeypatch):
    store = FactoryStateStore(db_path=tmp_path / "factory.db")
    stepped = threading.Event()
    monkeypatch.setattr(DeviceWorker, "step", lambda self: stepped.set())
    stop = start_worker(store, interval_secs=0.01)
    assert stepped.wait(1)
    started = time.monotonic()
    stop()
    assert time.monotonic() - started < 1
