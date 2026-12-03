"""The Clean-Room Run of ``projects verify`` (ADR 0144 decision 5, principles 6 and 10).

It proves that the project runs without the factory: from the fresh checkout the gate already used, with no
factory credential in the environment, it builds the image from the committed Portable Core (`Dockerfile`,
`docker-compose.yml`), starts a throwaway PostgreSQL from the project's own `docker-compose.db.yml` when it has the
`database` feature, applies the migrations with the compose `migrate` service, starts `web` and requires
`/api/health` to answer with every required check `ok`. Everything it starts is removed at the end (``down -v
--remove-orphans``) whatever happens: a failed stage, an exception, Ctrl-C or SIGTERM.

Every command goes through an injected Docker runner and the health read through an injected function, so the
stages, the cleanup and the environment are tested without Docker. Nothing here touches GitHub, the Central
Config Store, the Staging Environment or the network beyond what Docker does itself.
"""

from __future__ import annotations

import secrets
import signal
import tempfile
import threading
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from sandbox.projects._clean_room_env import free_port, write_throwaway_env
from sandbox.projects._gate import CommandResult, StepResult, docker_environment, run_command
from sandbox.projects._health import (
    HEALTH_PATH,
    HealthOutcome,
    await_health,
    fetch_health,
    required_checks,
)
from sandbox.projects._redact import scrub

STEP = "clean-room"
COMPOSE_FILE, DATABASE_COMPOSE_FILE, DOCKERFILE = "docker-compose.yml", "docker-compose.db.yml", "Dockerfile"
BUILD_TIMEOUT, MIGRATE_TIMEOUT, START_TIMEOUT, TEARDOWN_TIMEOUT = 1800, 600, 400, 300
# `docker compose up --wait` gives each container this long to become healthy.
WAIT_SECONDS = 120
# A just-started app gets this many reads, this far apart (two minutes), before the health stage fails.
HEALTH_ATTEMPTS, HEALTH_DELAY = 24, 5.0
OUTPUT_LIMIT = 1500
LOG_LINES = 40
STAGES = ("build", "migrate", "start", "health")


class DockerRunner(Protocol):
    """`run_command`'s shape: argv, working directory, environment, and a bound on the run."""

    def __call__(self, argv: Sequence[str], cwd: Path, env: Mapping[str, str], *, timeout: int) -> CommandResult: ...


def read_local_health(url: str, required: dict[str, str]) -> HealthOutcome:
    """Read `/api/health` of the run's own container with bounded retries (the Staging evaluation and retry)."""
    return await_health(url, required, fetch=fetch_health, attempts=HEALTH_ATTEMPTS, delay=HEALTH_DELAY)


@dataclass
class CleanRoomTools:
    """The seams of the run: the Docker runner, the health read, a free port, a unique project name, the environment."""

    docker: DockerRunner = run_command
    health: Callable[[str, dict[str, str]], HealthOutcome] = read_local_health
    port: Callable[[], int] = free_port
    name: Callable[[], str] = lambda: f"sf-clean-room-{secrets.token_hex(4)}"
    environ: Mapping[str, str] | None = None
    scratch: Path = field(default_factory=lambda: Path(tempfile.gettempdir()))


class CleanRoomError(Exception):
    """The run failed. `stage` is `docker`, `setup`, `build`, `migrate`, `start` or `health`; the message is safe to print."""

    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage
        self.message = message


def require_docker(tools: CleanRoomTools) -> None:
    """Stop with a clear message unless Docker and its Compose plugin answer here. There is no way to skip the run."""
    env = docker_environment(tools.environ)
    for argv in (("docker", "compose", "version"), ("docker", "info", "--format", "{{.ServerVersion}}")):
        result = tools.docker(argv, tools.scratch, env, timeout=60)
        if result.returncode != 0:
            detail = scrub(result.output.strip(), (), limit=400) or "no output"
            raise CleanRoomError(
                "docker", "Docker is required where verify runs: the Clean-Room Run builds and starts the project with "
                          f"`docker compose`, and `{' '.join(argv[:3])}` failed here (exit {result.returncode}): {detail}. "
                          "Install Docker with the Compose plugin, start it, and run verify again. There is no flag to skip it.")


def missing_docker_files(checkout: Path) -> list[str]:
    return [name for name in (DOCKERFILE, COMPOSE_FILE) if not (checkout / name).is_file()]


@contextmanager
def _signals_as_exceptions() -> Iterator[None]:
    """Turn SIGTERM and SIGHUP into an exit that unwinds the stack, so the `finally` that removes everything runs."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def handler(signum: int, _frame: object) -> None:
        raise SystemExit(128 + signum)

    previous: dict[int, object] = {}
    for number in (signal.SIGTERM, getattr(signal, "SIGHUP", None)):
        if number is not None:
            previous[number] = signal.signal(number, handler)
    try:
        yield
    finally:
        for number, old in previous.items():
            signal.signal(number, old)  # type: ignore[arg-type]


class _Run:
    def __init__(self, checkout: Path, tools: CleanRoomTools, database: bool, extra_secrets: Collection[str]):
        self.checkout, self.tools, self.database = checkout, tools, database
        self.secrets = tuple(extra_secrets)
        self.name = tools.name()
        self.web_port = tools.port()
        self.env = docker_environment(tools.environ) | {
            "WEB_PORT": str(self.web_port), "BUILDKIT_PROGRESS": "plain", "NO_COLOR": "1",
        }
        if database:
            self.env |= {"DATABASE_LOCAL_PORT": str(tools.port()), "DATABASE_CONTAINER_NAME": f"{self.name}-database"}

    def command(self, *args: str, profile: bool = False) -> list[str]:
        files = ["-f", COMPOSE_FILE] + (["-f", DATABASE_COMPOSE_FILE] if self.database else [])
        return ["docker", "compose", "--ansi", "never", "-p", self.name, *files, *(["--profile", "migrate"] if profile else []), *args]

    def execute(self, argv: Sequence[str], timeout: int) -> CommandResult:
        return self.tools.docker(argv, self.checkout, self.env, timeout=timeout)

    def hide(self, text: str) -> str:
        return scrub(text.strip(), self.secrets, limit=OUTPUT_LIMIT)

    def stage(self, stage: str, what: str, args: Sequence[str], timeout: int, *, profile: bool = False) -> None:
        result = self.execute(self.command(*args, profile=profile), timeout)
        if result.returncode != 0:
            how = f"timed out after {timeout} seconds" if result.returncode == 124 else f"exit {result.returncode}"
            raise CleanRoomError(stage, f"{what} failed ({how}). Output tail:\n{self.hide(result.output)}")

    def logs(self) -> str:
        done = self.execute(self.command("logs", "--no-color", "--tail", str(LOG_LINES), "web"), 60)
        return self.hide(done.output) if done.returncode == 0 and done.output.strip() else "(no container output)"

    def teardown(self, say: Callable[[str], None]) -> None:
        argv = self.command("down", "-v", "--remove-orphans", "--rmi", "local", profile=True)
        try:
            result = self.execute(argv, TEARDOWN_TIMEOUT)
            problem = None if result.returncode == 0 else f"exit {result.returncode}"
        except Exception as exc:  # noqa: BLE001 - a failed cleanup must be reported, not hide the run's own result
            problem = type(exc).__name__
        if problem:
            say(f"  WARNING: the clean-room cleanup failed ({problem}); remove what it left with: "
                f"docker compose -p {self.name} down -v --remove-orphans --rmi local")

    def go(self) -> HealthOutcome:
        self.stage("build", "`docker compose build`", ("build",), BUILD_TIMEOUT, profile=True)
        if self.database:
            self.stage("migrate", "Starting the throwaway database", ("up", "-d", "--wait", "--wait-timeout", str(WAIT_SECONDS), "database"), START_TIMEOUT)
            self.stage("migrate", "The `migrate` service", ("run", "--rm", "migrate"), MIGRATE_TIMEOUT, profile=True)
        try:
            self.stage("start", "Starting `web`", ("up", "-d", "--wait", "--wait-timeout", str(WAIT_SECONDS), "web"), START_TIMEOUT)
        except CleanRoomError as error:
            raise CleanRoomError("start", f"{error.message}\nContainer output tail:\n{self.logs()}") from None
        required = required_checks(["database"] if self.database else [])
        outcome = self.tools.health(f"http://127.0.0.1:{self.web_port}{HEALTH_PATH}", required)
        if not outcome.passed:
            shown = ", ".join(f"{k}={v}" for k, v in sorted(outcome.checks.items())) or "none"
            why = "; ".join(f"{feature}: {reason}" for feature, reason in outcome.failures.items())
            raise CleanRoomError("health", f"{HEALTH_PATH} of the started app does not show every required check `ok` "
                                           f"after {HEALTH_ATTEMPTS} reads. Checks reported: {shown}. {self.hide(why)}\n"
                                           f"Container output tail:\n{self.logs()}")
        return outcome


def run_clean_room(checkout: Path, installed: Collection[str], tools: CleanRoomTools, *,
                   say: Callable[[str], None] = print, secrets_to_hide: Collection[str] = ()) -> StepResult:
    """Run the project from `checkout` with only its Portable Core and return the `clean-room` step. Raises `CleanRoomError`.

    A project without the `web` feature's Docker files is skipped with the reason, the way the gate reports a missing
    test script. Whatever happens after the first command, the project's containers, network and volumes are removed.
    """
    missing = missing_docker_files(checkout)
    if missing:
        return StepResult(STEP, "skipped", f"the project has no {' or '.join(missing)} (the web feature's Docker files), so there is nothing to run")
    database = "database" in installed and (checkout / DATABASE_COMPOSE_FILE).is_file()
    try:
        throwaway = write_throwaway_env(checkout, database=database)
    except OSError as exc:
        raise CleanRoomError("setup", f"Cannot write the throwaway .env: {type(exc).__name__}") from None
    run = _Run(checkout, tools, database, (*secrets_to_hide, *throwaway))
    with _signals_as_exceptions():
        try:
            outcome = run.go()
        finally:
            run.teardown(say)
    steps = ["web built", "database migrated" if database else "no database feature", "app started"]
    checks = ", ".join(f"checks.{key}" for key in required_checks(["database"] if database else []).values())
    detail = f"{', '.join(steps)}, {HEALTH_PATH} ok" + (f" ({checks})" if checks else "") + (f" status {outcome.status}" if outcome.status else "")
    if "object-storage" in installed:
        detail += "; there is no throwaway object storage, so checks.storage is not required"
    return StepResult(STEP, "passed", detail + "; everything removed")
