"""Dependency installation and payload sync for a scaffolded project, with a clear message when GitHub is unreachable."""

from __future__ import annotations

import shutil
import socket
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from sandbox.projects._registry import FeatureRegistry

GITHUB_HOST = "github.com"
_PROBE_TIMEOUT_SECONDS = 5


@dataclass(frozen=True)
class InstallOutcome:
    installed: bool = False
    # Payload files the sync replaced because the installed package's copy differs from the local template's.
    resynced: tuple[str, ...] = ()
    message: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)


def github_reachable() -> bool:
    """Whether a TCP connection to github.com:443 opens. The packages are release assets served from there."""
    try:
        with socket.create_connection((GITHUB_HOST, 443), timeout=_PROBE_TIMEOUT_SECONDS):
            return True
    except OSError:
        return False


def _failure_message(project_dir: Path) -> str:
    if not github_reachable():
        return (
            f"{GITHUB_HOST} cannot be reached, so the factory packages could not be downloaded. They are GitHub Release "
            "tarballs (no registry and no token). The project is scaffolded locally and is complete except for its "
            f"dependencies: run `pnpm install` in {project_dir} when {GITHUB_HOST} is reachable, then "
            "`modal-sandbox projects sync <name>` to confirm the payload files match the installed packages."
        )
    return f"`pnpm install` failed (see its output above). Fix the cause, then run it again in {project_dir}."


def install_and_sync(project_dir: Path, registry: FeatureRegistry) -> InstallOutcome:
    """Runs `pnpm install` (which writes the lockfile) and then the payload sync against the installed packages."""
    if not shutil.which("pnpm"):
        return InstallOutcome(
            message=f"pnpm was not found on PATH; install it and run `pnpm install` in {project_dir}."
        )
    result = subprocess.run(["pnpm", "install", "--prefer-offline"], cwd=str(project_dir), check=False)
    if result.returncode != 0:
        return InstallOutcome(message=_failure_message(project_dir))

    from sandbox.projects._sync import SyncError, sync_project

    try:
        report = sync_project(project_dir, registry)
    except SyncError as exc:
        return InstallOutcome(installed=True, notes=(f"Payload sync did not run: {exc}",))
    resynced = tuple(change.path for change in report.differing if change.status in ("added", "updated"))
    notes = tuple(f"Note: {note}" for note in report.skipped)
    return InstallOutcome(installed=True, resynced=resynced, notes=notes)
