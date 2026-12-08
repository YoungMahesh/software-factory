"""The RunSink seam shared by the automation runtime peer modules."""

from types import SimpleNamespace

from sandbox.automation_runtime import RuntimeExecutor
from sandbox.automation_runtime._orchestration import capture_and_persist


class _Run:
    id = "a" * 32
    status = "running"
    orchestration = None


class _FailingShell:
    @staticmethod
    def threads():
        raise OSError("shell unavailable")


class _Sink:
    def __init__(self):
        self.writes = []

    @staticmethod
    def current(run):
        return run

    def persist(self, _run, _fence, **updates):
        self.writes.append(updates)

    def log(self, _run, _fence, line):
        self.writes.append({"logs": [line]})


class _Store:
    def __init__(self):
        self.row = SimpleNamespace(logs=[])
        self.writes = []

    def get_run(self, _run_id):
        return self.row

    def update_run(self, _run_id, *, fence=None, **updates):
        assert fence == 7
        self.writes.append(updates)
        for key, value in updates.items():
            setattr(self.row, key, value)
        return self.row


def test_snapshot_failure_persists_its_diagnostic_through_the_sink():
    sink = _Sink()

    capture_and_persist(sink, _FailingShell(), _Run(), "thread-orc", {}, 7)

    assert sink.writes == [
        {"logs": ["Orchestration snapshot unavailable: OSError: shell unavailable"]}
    ]


def test_snapshot_failure_logs_through_the_executor_adapter():
    store = _Store()
    executor = RuntimeExecutor.__new__(RuntimeExecutor)
    executor.store = store
    executor.clock = lambda: 0

    capture_and_persist(executor, _FailingShell(), _Run(), "thread-orc", {}, 7)

    assert store.row.logs[-1].endswith(
        "Orchestration snapshot unavailable: OSError: shell unavailable"
    )
