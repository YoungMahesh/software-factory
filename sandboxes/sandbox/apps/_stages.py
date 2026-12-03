"""The Launch Request stage table: each stage's status, operator label and resume point.

`_pipeline.py` interprets this table, and `_models.py` derives `RESUMABLE_STEPS`
from it. `LaunchStatus` stays an explicit Literal in `_models.py`; the agreement
tests in `tests/test_apps/test_stages.py` pin the two to each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._models import LaunchStatus


@dataclass(frozen=True)
class Stage:
    """One pipeline stage. `repo_label` (with `{repo}`) replaces `label` when the app is backed by a repository."""

    status: LaunchStatus
    label: str
    resumable: bool
    repo_label: str | None = None

    def label_for(self, repo: str | None) -> str:
        if repo and self.repo_label is not None:
            return self.repo_label.format(repo=repo)
        return self.label


STAGES: tuple[Stage, ...] = (
    Stage("launching_sandbox", "Provisioning Modal sandbox", resumable=False),
    Stage("scaffolding_workspace", "Preparing local Git workspace", resumable=True, repo_label="Cloning {repo}"),
    Stage("waiting_t3", "Waiting for T3 Code Server", resumable=True),
    Stage("starting_thread", "Starting agent thread", resumable=True),
)


def validate_stages(stages: tuple[Stage, ...]) -> None:
    """Raises ValueError for a duplicate status, a blank label or a repository label without `{repo}`."""
    seen: set[str] = set()
    for entry in stages:
        if entry.status in seen:
            raise ValueError(f"duplicate launch stage status: {entry.status}")
        seen.add(entry.status)
        if not entry.label.strip():
            raise ValueError(f"launch stage {entry.status} has no label")
        if entry.repo_label is not None and "{repo}" not in entry.repo_label:
            raise ValueError(f"launch stage {entry.status} repo_label has no {{repo}} placeholder")


def stage(status: str) -> Stage:
    """Returns the stage declared for `status`; raises KeyError for a status that is not a pipeline stage."""
    for entry in STAGES:
        if entry.status == status:
            return entry
    raise KeyError(status)


def resumable_statuses() -> tuple[str, ...]:
    """Returns the statuses a failed Launch Request can resume from, in pipeline order."""
    return tuple(entry.status for entry in STAGES if entry.resumable)


validate_stages(STAGES)
