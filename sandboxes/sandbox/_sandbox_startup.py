"""Apply factory-owned agent defaults before fresh or snapshot services start."""

import json
from importlib.resources import files
from typing import Any, Callable

from sandbox._t3_snapshot import snapshot_startup_args


CODEX_SYSTEM_CONFIG = "/etc/codex/config.toml"
CLAUDE_MANAGED_MEMORY = "/etc/claude-code/CLAUDE.md"

# startup.sh ends by replacing itself with `sleep infinity`, after repository
# dependencies and service startup. Modal's runtime agent is PID 1, so inspect
# the process table. No readiness file inherited from a snapshot is trusted.
STARTUP_READY_CHECK = """
from pathlib import Path
import sys

for path in Path('/proc').glob('[0-9]*/cmdline'):
    try:
        command = path.read_bytes().rstrip(b'\\0').split(b'\\0')
    except OSError:
        continue
    if command in ([b'sleep', b'infinity'], [b'/usr/bin/sleep', b'infinity'], [b'/bin/sleep', b'infinity']):
        sys.exit(0)
sys.exit(1)
""".strip()


def wait_for_startup(sandbox: Any, log: Callable[[str], None], *, timeout: int = 600) -> None:
    """Reject stopped or unfinished containers before publishing launch success."""
    def check_running() -> None:
        code = sandbox.poll()
        if isinstance(code, int):
            detail = (sandbox.stderr.read() or "").strip()[-4000:]
            raise RuntimeError(f"Container terminated with exit code {code}: {detail}")

    check_running()
    log("⏳ Waiting for repository dependencies and sandbox startup to finish...")
    try:
        try:
            sandbox.wait_until_ready(timeout=timeout)
        except Exception as exc:
            check_running()
            raise RuntimeError(f"Sandbox startup did not complete within {timeout} seconds: {exc}") from exc
        check_running()
    except Exception:
        # Only this newly created sandbox is owned by the failed launch.
        try:
            sandbox.terminate(wait=True)
        except Exception:
            pass
        raise
    log("✓ Sandbox startup completed.")


def _sandbox_has_t3(sandbox: Any) -> bool | None:
    """Checks a restored image for T3; returns None when the probe cannot run."""
    try:
        process = sandbox.exec("sh", "-c", "test -x /opt/t3/t3 || command -v t3 >/dev/null", timeout=10)
        return process.wait() == 0
    except Exception:
        return None

# Passed by the launcher, rather than baked into startup.sh, so historical
# snapshots receive current defaults too. No profile volume is modified, and a
# failed write exits before any service starts. argv: JSON {path: text}, command...
INSTALL_DEFAULTS = """
import json
import os
from pathlib import Path
import shutil
import sys

for name, text in json.loads(sys.argv[1]).items():
    path = Path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(text, encoding='utf-8')
    temporary.chmod(0o644)
    temporary.replace(path)
if os.environ.get('RESUME_SNAPSHOT') == '1' and not (Path('/opt/t3/t3').is_file() or shutil.which('t3')):
    for name in ('ENABLE_T3', 'ENABLE_BROWSER', 'ENABLE_T3_PERSISTENCE', 'T3_PORT', 'T3_USAGE_VOLUME'):
        os.environ.pop(name, None)
os.execvp(sys.argv[2], sys.argv[2:])
""".strip()


def sandbox_defaults() -> dict[str, str]:
    """System files that make native subagents and `delegate_task` use the cheap models."""
    shared = files("shared")
    return {
        CODEX_SYSTEM_CONFIG: shared.joinpath("codex-config.toml").read_text(encoding="utf-8"),
        CLAUDE_MANAGED_MEMORY: shared.joinpath("claude-managed-memory.md").read_text(encoding="utf-8"),
    }


def sandbox_startup_args(
    branch: str, startup_script: str, *, from_snapshot: bool = False,
) -> tuple[str, ...]:
    """Install system agent defaults, reset cloned identity, then start services."""
    command = (
        snapshot_startup_args(branch, startup_script)
        if from_snapshot else ("bash", startup_script, branch)
    )
    return ("python3", "-c", INSTALL_DEFAULTS, json.dumps(sandbox_defaults()), *command)
