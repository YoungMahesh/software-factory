"""Fakes for the Clean-Room Run: a Docker runner that records every command, and a loopback health read."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from sandbox.projects._clean_room import CleanRoomTools
from sandbox.projects._gate import CommandResult
from sandbox.projects._health import HealthOutcome, await_health

PORTS = iter(range(41000, 42000))
NAME = "sf-clean-room-test"


def subcommand(argv: Sequence[str]) -> str:
    """`build`, `up database`, `up web`, `run migrate`, `logs`, `down`, `compose version` or `info`: what a command does."""
    words = list(argv)
    if words[:3] == ["docker", "compose", "version"]:
        return "compose version"
    if words[:2] == ["docker", "info"]:
        return "info"
    for verb in ("build", "up", "run", "logs", "down"):
        if verb in words[2:]:
            return f"{verb} {words[-1]}" if verb in ("up", "run") else verb
    return " ".join(words)


class FakeDocker:
    """The Docker runner. Every call is kept, with the `.env` the checkout held at that moment (it is deleted later).

    `results` maps a subcommand (see `subcommand`) to the result it answers, or to a function of the `.env` text that
    returns it; `before` maps one to a callback that runs first and may raise, to prove the cleanup runs when a
    stage raises or the process is told to stop.
    """

    def __init__(self, results: dict[str, CommandResult] | None = None, before: dict[str, Callable[[], None]] | None = None):
        self.results: dict = results or {}
        self.before = before or {}
        self.calls: list[tuple[tuple[str, ...], Path, dict[str, str], int]] = []
        self.env_files: list[str | None] = []

    def __call__(self, argv, cwd, env, *, timeout):
        self.calls.append((tuple(argv), Path(cwd), dict(env), timeout))
        env_file = Path(cwd) / ".env"
        self.env_files.append(env_file.read_text(encoding="utf-8") if env_file.is_file() else None)
        key = subcommand(argv)
        if key in self.before:
            self.before[key]()
        result = self.results.get(key, CommandResult(0, f"{key} ok"))
        return result(self.env_files[-1]) if callable(result) else result

    @property
    def keys(self) -> list[str]:
        return [subcommand(call[0]) for call in self.calls]

    def argv(self, key: str) -> tuple[str, ...]:
        return next(call[0] for call in self.calls if subcommand(call[0]) == key)


class FakeLocalHealth:
    """The loopback health read: bodies (or errors) are consumed one per attempt; the real evaluation and retry run."""

    def __init__(self, *answers: dict | Exception):
        self.answers = list(answers) or [{"status": "ok", "checks": {"database": "ok"}}]
        self.urls: list[str] = []
        self.sleeps: list[float] = []
        self.required: list[dict[str, str]] = []

    def fetch(self, url: str) -> dict:
        self.urls.append(url)
        answer = self.answers[min(len(self.urls) - 1, len(self.answers) - 1)]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def __call__(self, url, required) -> HealthOutcome:
        self.required.append(dict(required))
        return await_health(url, required, fetch=self.fetch, attempts=3, sleep=self.sleeps.append)


def tools(docker: FakeDocker | None = None, health: FakeLocalHealth | None = None, *, environ: dict[str, str] | None = None,
          scratch: Path | None = None) -> CleanRoomTools:
    result = CleanRoomTools(docker=docker or FakeDocker(), health=health or FakeLocalHealth(), port=lambda: next(PORTS),
                            name=lambda: NAME, environ=environ if environ is not None else {"PATH": "/usr/bin", "HOME": "/home/op"})
    if scratch is not None:
        result.scratch = scratch
    return result
