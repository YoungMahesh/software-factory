from types import SimpleNamespace

import pytest

from sandbox.automation_runtime._dispatch import wait_t3_ready
from sandbox.automation_runtime._docker import DockerError


class FakeContainer:
    """A container whose T3 tool never answers; `state` is what docker inspect reports."""

    name = "factory-automation-test"

    def __init__(self, state, logs=""):
        self.state = state
        self.logs = logs
        self.tool_calls = 0

    def tool(self, tool, **_):
        self.tool_calls += 1
        raise RuntimeError("connection refused")

    def command(self, *args, check=True, **_):
        if args[0] == "inspect":
            return SimpleNamespace(returncode=0, stdout=self.state, stderr="")
        if args[0] == "logs":
            return SimpleNamespace(returncode=0, stdout=self.logs, stderr="")
        raise AssertionError(args)


def _clock(limit_seconds):
    now = {"t": 0.0}
    remaining = lambda: max(0, limit_seconds - now["t"])
    sleep = lambda seconds: now.__setitem__("t", now["t"] + seconds)
    return remaining, sleep


def test_a_stopped_container_fails_at_once_with_its_exit_code_and_log_tail():
    container = FakeContainer("exited 78", logs="A T3 Code server already owns /state/t3/userdata")
    remaining, sleep = _clock(limit_seconds=2700)
    with pytest.raises(DockerError) as raised:
        wait_t3_ready(container, lambda: None, remaining, sleep)
    message = str(raised.value)
    assert "exit code 78" in message and "already owns" in message
    assert container.tool_calls == 1


def test_a_running_container_still_waits_until_the_deadline():
    container = FakeContainer("running 0")
    remaining, sleep = _clock(limit_seconds=30)
    with pytest.raises(DockerError, match="before the run deadline"):
        wait_t3_ready(container, lambda: None, remaining, sleep)
    assert container.tool_calls > 1
