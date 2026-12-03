"""The common verification gate (ADR 0135 decision 4, ADR 0138 step 5): install, typecheck, build, project tests.

The project's own package manager and lockfile decide how it installs: pnpm 12 or newer from `pnpm-lock.yaml`,
or npm 11 or newer from `package-lock.json`, the two ADR 0141 supports. Every command runs through an injected
runner in a scrubbed environment, so the project's install scripts, build and tests never see the operator's
GitHub token, SSH key or Staging Credentials. Nothing here touches GitHub, the Central Config Store or the network
itself.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

OUTPUT_TAIL_CHARS = 3000
# Variables a package manager or Node needs. Everything else, in particular credentials, is left out.
_ENV_ALLOWLIST = frozenset({
    "PATH", "USER", "LANG", "LC_ALL", "TERM", "TZ", "TMPDIR", "SHELL", "PNPM_HOME", "COREPACK_HOME",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
})
# `npm init` writes this placeholder as the `test` script: it fails by design and means "no tests".
_NPM_PLACEHOLDER_TEST = re.compile(r"no test specified")
PNPM_UPGRADE_NOTE = (
    "A lockfile written by pnpm 10 or older cannot reinstall the factory's URL tarballs: regenerate it with "
    "pnpm 12 or newer (the template uses 12.25.1) and commit it, then run verify again."
)


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    output: str = ""


Runner = Callable[[Sequence[str], Path, Mapping[str, str]], CommandResult]


class GateError(RuntimeError):
    """A gate step cannot run or failed. The message is safe to print."""


@dataclass(frozen=True)
class PackageManager:
    name: str
    lockfile: str
    install: tuple[str, ...]
    minimum_major: int

    def run(self, script: str) -> tuple[str, ...]:
        return (self.name, "run", script)


_MANAGERS = (
    PackageManager("pnpm", "pnpm-lock.yaml", ("pnpm", "install", "--frozen-lockfile"), 12),
    PackageManager("npm", "package-lock.json", ("npm", "ci"), 11),
)
_UNSUPPORTED_LOCKFILES = {"yarn.lock": "Yarn", "bun.lock": "Bun", "bun.lockb": "Bun"}


@dataclass(frozen=True)
class StepResult:
    name: str
    status: str  # "passed", "failed" or "skipped"
    detail: str = ""


def gate_environment(home: Path, source: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment the project's commands run in: tool basics and a throwaway HOME, never the operator's credentials.

    A fresh HOME keeps the operator's `~/.npmrc` and other dotfiles away from the project's install scripts and tests.
    """
    source = os.environ if source is None else source
    env = {key: value for key, value in source.items() if key in _ENV_ALLOWLIST}
    env.update({"HOME": str(home), "CI": "1", "NEXT_TELEMETRY_DISABLED": "1", "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0"})
    if "COREPACK_HOME" not in env:
        cache = _corepack_cache(source)
        if cache is not None:
            env["COREPACK_HOME"] = str(cache)
    return env


# What the Docker CLI and `docker compose` need to find the daemon and their plugins. Nothing else: not a proxy URL
# (it may carry a password), not a Node or package-manager setting, not a token or key.
_DOCKER_BASICS = frozenset({"PATH", "USER", "LANG", "LC_ALL", "TERM", "TZ", "TMPDIR"})
_DOCKER_SETTINGS = frozenset({
    "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY", "XDG_RUNTIME_DIR",
})
DOCKER_ENV_KEYS = _DOCKER_BASICS | _DOCKER_SETTINGS | {"HOME"}


def docker_environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment of the Clean-Room Run's Docker commands: the gate's tool basics plus Docker's own settings.

    It is narrower than `gate_environment`. The real HOME is kept, because the Docker client reads its configuration
    and Compose plugin from there, and the commands run no project code on the host: the project's code runs in the
    containers, which receive only what the compose files and the throwaway `.env` give them. No factory credential
    (GitHub token, SSH key, age key, Resource Plane or Staging variable) is ever passed.
    """
    source = os.environ if source is None else source
    env = {key: value for key, value in source.items() if key in _DOCKER_BASICS | _DOCKER_SETTINGS}
    env["HOME"] = source.get("HOME") or str(Path.home())
    return env


def _corepack_cache(source: Mapping[str, str]) -> Path | None:
    """A Corepack cache that outlives the throwaway HOME, so a run does not download the package manager again.

    It lives in the factory's own cache directory (`$XDG_CACHE_HOME`, else `~/.cache`) and holds only downloaded
    package-manager binaries, never credentials. If it cannot be created the run falls back to Corepack's default,
    which is the throwaway HOME.
    """
    base = source.get("XDG_CACHE_HOME") or str(Path(source.get("HOME") or Path.home()) / ".cache")
    cache = Path(base) / "software-factory" / "corepack"
    try:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        return None
    return cache


def run_command(argv: Sequence[str], cwd: Path, env: Mapping[str, str], *, timeout: int = 1800) -> CommandResult:
    """The real runner: output is captured, bounded, and never inherits the operator's environment."""
    try:
        done = subprocess.run(
            list(argv), cwd=cwd, env=dict(env), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, timeout=timeout, check=False,
        )
    except FileNotFoundError:
        return CommandResult(127, f"{argv[0]}: command not found")
    except subprocess.TimeoutExpired:
        return CommandResult(124, f"timed out after {timeout} seconds")
    return CommandResult(done.returncode, done.stdout.decode("utf-8", errors="replace")[-OUTPUT_TAIL_CHARS:])


def detect_package_manager(checkout: Path) -> PackageManager:
    """pnpm or npm from the one lockfile the project commits; anything else is refused with the reason."""
    present = [manager for manager in _MANAGERS if (checkout / manager.lockfile).is_file()]
    other = [label for name, label in _UNSUPPORTED_LOCKFILES.items() if (checkout / name).is_file()]
    if len(present) + len(other) > 1:
        names = [m.lockfile for m in present] + [n for n in _UNSUPPORTED_LOCKFILES if (checkout / n).is_file()]
        raise GateError(f"The project commits several lockfiles ({', '.join(names)}); keep only the one it installs with.")
    if other:
        raise GateError(f"The project installs with {other[0]}; verify supports pnpm (pnpm-lock.yaml) and npm (package-lock.json).")
    if not present:
        raise GateError("The project has no pnpm-lock.yaml or package-lock.json; verify installs only from a committed lockfile.")
    return present[0]


def _major(output: str) -> int | None:
    """The major version on the last non-empty line, so a download banner or other first-run noise before it is ignored."""
    lines = [line for line in output.splitlines() if line.strip()]
    match = re.match(r"\s*v?(\d+)\.", lines[-1]) if lines else None
    return int(match.group(1)) if match else None


def _tail(output: str, limit: int = 1200) -> str:
    text = output.strip()
    return text[-limit:] if len(text) > limit else text


Report = Callable[[StepResult], None]


def install_dependencies(checkout: Path, manager: PackageManager, run: Runner, env: Mapping[str, str],
                         report: Report) -> None:
    """Check the tool's version (ADR 0141), then install from the lockfile without changing it."""
    found = run((manager.name, "--version"), checkout, env)
    major = _major(found.output) if found.returncode == 0 else None
    if major is None:
        raise GateError(f"Cannot run `{manager.name} --version` here: {_tail(found.output) or 'no output'}")
    if major < manager.minimum_major:
        raise GateError(f"{manager.name} {major} is too old: verify needs {manager.name} {manager.minimum_major} or newer. "
                        + (PNPM_UPGRADE_NOTE if manager.name == "pnpm" else ""))
    result = run(manager.install, checkout, env)
    command = " ".join(manager.install)
    if result.returncode != 0:
        report(StepResult("install", "failed", command))
        note = f" {PNPM_UPGRADE_NOTE}" if manager.name == "pnpm" else ""
        raise GateError(f"`{command}` failed (exit {result.returncode}).{note}\n{_tail(result.output)}")
    report(StepResult("install", "passed", command))


def _scripts(checkout: Path) -> dict[str, str]:
    try:
        data = json.loads((checkout / "package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateError(f"Cannot read the project's package.json: {exc}") from None
    scripts = data.get("scripts") if isinstance(data, dict) else None
    return {str(k): str(v) for k, v in scripts.items()} if isinstance(scripts, dict) else {}


def run_checks(checkout: Path, manager: PackageManager, run: Runner, env: Mapping[str, str], report: Report) -> None:
    """Typecheck, build, then the project's tests. A typecheck or build failure raises; test failures are reported.

    The root `package.json` must define `typecheck` and `build`: a gate that cannot run proves nothing. A project
    without a real `test` script has no tests to fail, and says so rather than passing silently.
    """
    scripts = _scripts(checkout)
    for name in ("typecheck", "build"):
        if name not in scripts:
            raise GateError(f"The project's package.json defines no `{name}` script, so the {name} step cannot run.")
        command = " ".join(manager.run(name))
        result = run(manager.run(name), checkout, env)
        if result.returncode != 0:
            report(StepResult(name, "failed", command))
            raise GateError(f"`{command}` failed (exit {result.returncode}).\n{_tail(result.output)}")
        report(StepResult(name, "passed", command))
    test = scripts.get("test")
    if test is None or _NPM_PLACEHOLDER_TEST.search(test):
        report(StepResult("tests", "skipped", "the project defines no test script"))
        return
    command = " ".join(manager.run("test"))
    result = run(manager.run("test"), checkout, env)
    if result.returncode == 0:
        report(StepResult("tests", "passed", command))
    else:
        report(StepResult("tests", "failed", f"{command} exited {result.returncode}\n{_tail(result.output)}"))
