"""Explicitly started device reconciliation loop with bounded shutdown."""

import logging
import threading
import time

from . import _service, _store


class DeviceWorker:
    def __init__(self, store, client=None, protocol=None, stopping=lambda: False):
        self.store, self.client, self.protocol, self.stopping = store, client, protocol, stopping
        self._next_checks = {}

    def step(self):
        # No discovery or login starts occur in the worker. It only observes retained rows.
        for row in _store.read(self.store).devices:
            if self.stopping():
                break
            if row.status == "removed":
                self._next_checks.pop(row.id, None)
                continue
            now = time.monotonic()
            if now < self._next_checks.get(row.id, 0):
                continue
            active = row.attempt and (row.attempt.get("cancel_requested") or
                                      row.attempt.get("phase") not in _service.TERMINAL)
            self._next_checks[row.id] = now + (3 if active or row.status == "waiting_for_approval" else 30)
            try:
                _service.refresh(self.store, row.id, self.client, self.protocol)
            except _service.DeviceSignInError as exc:
                _record_failure(self.store, row, exc)


def _record_failure(store, row, error):
    # Local failure metadata can be saved after account disconnection;
    # it never restores a key, session, or remote result.
    def mark(state):
        current = next((item for item in state.devices if item.id == row.id), None)
        if current and current.generation == row.generation and current.status != "removed":
            status = {"unauthorized": "reauth_required", "offline": "offline"}.get(error.code, "error")
            _service._mark_remote_failure(current, status, str(error))
        return state
    _store.modify(store, mark)


def start_worker(store, *, client=None, protocol=None, interval_secs=3.0):
    halted = threading.Event()
    worker = DeviceWorker(store, client, protocol, halted.is_set)

    def run():
        while not halted.wait(interval_secs):
            try:
                worker.step()
            except Exception:  # noqa: BLE001 - keep worker alive without logging secrets
                logging.getLogger(__name__).warning("Device reconciliation could not finish this cycle.")

    thread = threading.Thread(target=run, name="device-sign-in-reconciliation", daemon=True)
    thread.start()

    def stop():
        halted.set()
        thread.join()
        close = getattr(client, "close", None)
        if callable(close):
            close()

    return stop
