"""The startup phases and stages of ``shared/startup.sh``, declared once (ADR 0150 decision 5).

``startup.sh`` keeps everything that is not option-specific and runs the ``STARTUP_PHASES`` in order. A phase is
the directory ``shared/startup.d/<phase>/``; the script sources the ``NN-name.sh`` files of a phase in file order.
A ``Stage`` is one such file, owned by a Launch Option. The file holds the option's block of the script unchanged,
including its guard on the ``ENABLE_*`` variable the option sets, so an option that is off runs nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Phase:
    """A point of ``startup.sh`` where the stage scripts of the options run."""

    name: str
    summary: str


@dataclass(frozen=True)
class Stage:
    """A stage script of a Launch Option: ``startup.d/<phase>/<rank>-<name>.sh``.

    ``rank`` orders the stages of one phase (two digits, so file order is rank order). One option may own several
    stages, in the same phase or in different ones.
    """

    phase: str
    name: str
    rank: int

    @property
    def filename(self) -> str:
        return f"{self.rank:02d}-{self.name}.sh"

    @property
    def path(self) -> str:
        """Path relative to ``startup.d``."""
        return f"{self.phase}/{self.filename}"


STAGE_NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")

# In the order startup.sh runs them.
STARTUP_PHASES: tuple[Phase, ...] = (
    Phase("daemons", "Start background daemons (Cloudflare Tunnel, dockerd) before the repository is cloned."),
    Phase("tooling", "Set up each option's tooling and install its on-demand check-* utility, after the workspace is ready."),
    Phase("credentials", "Retain or purge SOPS credentials, after the tooling credentials were configured."),
    Phase("services", "Start the option services (XFCE desktop, T3 Code server) once the sandbox is ready."),
)
