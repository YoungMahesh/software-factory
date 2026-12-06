"""Explicitly started device reconciliation loop with bounded shutdown."""

import threading

from . import _service, _store


class DeviceWorker:
    def __init__(self, store, client=None, protocol=None):
        self.store, self.client, self.protocol = store, client, protocol

    def step(self):
        # No discovery or login starts occur in the worker. It only observes retained rows.
        for row in _store.read(self.store).devices:
            if row.status == "removed":
                continue
            if row.attempt or row.status in {"connecting", "waiting_for_approval", "offline"}:
                try:
                    _service.refresh(self.store, row.id, self.client, self.protocol)
                except _service.DeviceSignInError as exc:
                    # Network results are represented with fixed, sanitized text only.
                    try:
                        _service._update(self.store, row.id, row.generation, lambda current: _mark_failure(current, str(exc)))
                    except _service.DeviceSignInError:
                        pass


def _mark_failure(row, message):
    row.error = message
    row.status = "offline" if "offline" in message.lower() else row.status
    if row.attempt:
        row.attempt["phase"] = "interrupted"
        row.attempt["authorization_url"] = None


def start_worker(store, *, client=None, protocol=None, interval_secs=3.0):
    halted = threading.Event()
    worker = DeviceWorker(store, client, protocol)

    def run():
        while not halted.wait(interval_secs):
            try:
                worker.step()
            except Exception:
                continue

    thread = threading.Thread(target=run, name="device-sign-in-reconciliation", daemon=True)
    thread.start()

    def stop():
        halted.set()
        thread.join()
        close = getattr(client, "close", None)
        if callable(close):
            close()

    return stop
