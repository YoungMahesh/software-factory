"""The throwaway `.env` and ports of the Clean-Room Run (ADR 0144 decision 5).

The file is made only from the project's committed `.env.example` (when it has one) and from random values made
here. It never reads an operator's or the factory's `.env`, a process environment variable or any other file, so
nothing private can reach the project's containers through it.
"""

from __future__ import annotations

import re
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path

# The credentials and name of the database in the project's own `docker-compose.db.yml`, reached from `web` and
# `migrate` by the service name `database` (the header of the Portable Core's `docker-compose.yml`).
THROWAWAY_DATABASE_URL = "postgres://postgres:postgres@database:5432/app"
MAX_EXAMPLE_BYTES = 65536
_SECRET_NAME = re.compile(
    r"SECRET|TOKEN|PASSWORD|PASSWD|PASSPHRASE|PRIVATE|CREDENTIAL|SALT|SIGNING|APIKEY|ACCESS_?KEY|(?:^|_)KEY(?:_|$)",
    re.IGNORECASE,
)
_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


@dataclass(frozen=True)
class ThrowawayEnv:
    text: str
    # The random values written, so output that echoes one can be hidden before it is printed.
    secrets: tuple[str, ...]


def throwaway_env(example: str, *, database: bool) -> ThrowawayEnv:
    """`example` with every secret-named variable replaced by a random value, and `DATABASE_URL` by the throwaway one.

    Comments, blank lines and every other value are kept as the project committed them. `DATABASE_URL` is set only
    when the project has the `database` feature; without it the run has no database.
    """
    made: list[str] = []
    lines: list[str] = []
    seen_database_url = False
    for line in example.splitlines():
        match = _ASSIGNMENT.match(line)
        name = match.group(1) if match else ""
        if database and name == "DATABASE_URL":
            lines.append(f"DATABASE_URL={THROWAWAY_DATABASE_URL}")
            seen_database_url = True
        elif name and _SECRET_NAME.search(name):
            value = secrets.token_urlsafe(32)
            made.append(value)
            lines.append(f"{name}={value}")
        else:
            lines.append(line)
    if database and not seen_database_url:
        lines.append(f"DATABASE_URL={THROWAWAY_DATABASE_URL}")
    return ThrowawayEnv("\n".join(lines) + "\n", tuple(made))


def write_throwaway_env(checkout: Path, *, database: bool) -> tuple[str, ...]:
    """Write the checkout's `.env` (the compose files require one) and return the random values it holds.

    A `.env` the project committed is replaced: it is a copy in a scratch directory, and the run must start from
    the documented `.env.example` alone. The file is private to this process while it exists.
    """
    example_path = checkout / ".env.example"
    example = ""
    if example_path.is_file():
        example = example_path.read_bytes()[:MAX_EXAMPLE_BYTES].decode("utf-8", errors="replace")
    env = throwaway_env(example, database=database)
    target = checkout / ".env"
    target.unlink(missing_ok=True)
    target.touch(mode=0o600)
    target.write_text(env.text, encoding="utf-8")
    return env.secrets


def free_port() -> int:
    """A TCP port nothing listens on at this moment, on the loopback address."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
