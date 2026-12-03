"""Read ``ADMIN_TOKEN`` from the Resource Plane ``.env`` on the Factory Host, and say why it failed.

The remote command only runs ``cat`` on one quoted path. Finding the line and
stripping quotes happens here in Python, so there is no nested shell quoting
and a quoted, unquoted, single-quoted or CRLF value all read the same way.
The token value is never part of a message, a ``repr`` or a log line.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import shlex
import subprocess
from typing import Callable

from sandbox._infra_helpers import VpsSshConfig, build_ssh_cmd
from sandbox.host_key import HostKeyError, explain_ssh_failure

TOKEN_KEY = "ADMIN_TOKEN"
EXIT_NO_FILE = 44  # chosen by this command; ssh itself uses 255 for "could not connect"
SSH_FAILED = 255
_STDERR_TAIL = 200

FOUND = "found"
UNREACHABLE = "unreachable"
NO_FILE = "no-file"
NO_LINE = "no-line"
EMPTY = "empty"
REMOTE_ERROR = "remote-error"
HOST_KEY = "host-key"

_LINE = re.compile(rf"^\s*(?:export\s+)?{TOKEN_KEY}\s*=(.*)$")


@dataclass(frozen=True)
class RemoteTokenResult:
    """Outcome of reading the remote token: the value (only when found) or the reason it is missing."""

    status: str
    reason: str = ""
    token: str | None = field(default=None, repr=False)

    @property
    def found(self) -> bool:
        return self.status == FOUND


def remote_read_command(config: VpsSshConfig) -> str:
    """The command text run on the host: exit 44 when the file is absent, else ``cat`` it."""
    path = shlex.quote(f"{config.remote_dir.rstrip('/')}/.env")
    return f"if [ ! -f {path} ]; then exit {EXIT_NO_FILE}; fi; cat -- {path}"


def extract_token(env_text: str) -> str | None:
    """The value of the last ``ADMIN_TOKEN=`` line (last wins, as in Compose), or ``None`` when no line exists."""
    value: str | None = None
    for raw in env_text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        match = _LINE.match(raw)
        if not match:
            continue
        text = match.group(1).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
            value = text[1:-1]
        else:
            value = re.split(r"\s+#", text, maxsplit=1)[0].strip()
    return value


def _tail(stderr: str) -> str:
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    return (lines[-1] if lines else "")[-_STDERR_TAIL:]


def read_remote_admin_token(
    config: VpsSshConfig,
    timeout: int = 15,
    *,
    run: Callable[..., subprocess.CompletedProcess] | None = None,
) -> RemoteTokenResult:
    """Reads ``ADMIN_TOKEN`` over SSH. Returns a result that always says what happened."""
    target = f"{config.user}@{config.host}:{config.port}"
    env_path = f"{config.remote_dir.rstrip('/')}/.env"
    try:
        cmd = build_ssh_cmd(config, remote_read_command(config))
    except HostKeyError as exc:
        return RemoteTokenResult(HOST_KEY, str(exc))
    try:
        res = (run or subprocess.run)(cmd, timeout=timeout, capture_output=True, text=True, check=False)
    except subprocess.TimeoutExpired:
        return RemoteTokenResult(UNREACHABLE, f"cannot connect to {target}: no answer within {timeout}s")
    except OSError as exc:
        return RemoteTokenResult(UNREACHABLE, f"cannot run ssh to reach {target}: {type(exc).__name__}")

    if res.returncode == SSH_FAILED:
        refused = explain_ssh_failure(res.stderr or "", config.host, config.port)
        if refused:
            return RemoteTokenResult(HOST_KEY, refused)
        tail = _tail(res.stderr)
        return RemoteTokenResult(
            UNREACHABLE,
            f"cannot connect to {target} (ssh exit status {res.returncode})" + (f": {tail}" if tail else ""),
        )
    if res.returncode == EXIT_NO_FILE:
        return RemoteTokenResult(NO_FILE, f"{env_path} does not exist on {config.host}")
    if res.returncode != 0:
        tail = _tail(res.stderr)
        return RemoteTokenResult(
            REMOTE_ERROR,
            f"reading {env_path} on {config.host} failed (exit status {res.returncode})" + (f": {tail}" if tail else ""),
        )

    token = extract_token(res.stdout or "")
    if token is None:
        return RemoteTokenResult(NO_LINE, f"{env_path} on {config.host} has no {TOKEN_KEY}= line")
    if not token:
        return RemoteTokenResult(EMPTY, f"{TOKEN_KEY} in {env_path} on {config.host} is empty")
    return RemoteTokenResult(FOUND, token=token)
