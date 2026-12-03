"""The Launch Request stage table: each stage's status, its labels and its resume point.

`_pipeline.py` and `_hosting.py` interpret this table, and `_models.py` derives
`STEP_DEFINITIONS` and `RESUMABLE_STEPS` from it. `LaunchStatus` stays an explicit
Literal in `_models.py`; the agreement tests in `tests/test_apps/test_stages.py`
pin the two to each other.

A stage carries three kinds of label, because the operator sees each one in a
different place:
- `step_label`: the checklist entry of the Launch Request (`STEP_DEFINITIONS`).
- `progress_label`: the label recorded when the stage starts (`repo_progress_label`
  replaces it, with `{repo}`, for a repository-backed app).
- `resume_label`: the label recorded when a failed Launch Request resumes at the stage.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ._models import LaunchStatus


@dataclass(frozen=True)
class Stage:
    status: LaunchStatus
    step_label: str
    progress_label: str
    resumable: bool
    repo_progress_label: str | None = None
    resume_label: str | None = None

    def progress_label_for(self, repo: str | None) -> str:
        if repo and self.repo_progress_label is not None:
            return self.repo_progress_label.format(repo=repo)
        return self.progress_label


STAGES: tuple[Stage, ...] = (
    Stage(
        "launching_sandbox", "Provisioning Modal sandbox", "Launching new sandbox", resumable=False,
    ),
    Stage(
        "scaffolding_workspace", "Preparing Git workspace", "Preparing local Git workspace", resumable=True,
        repo_progress_label="Cloning {repo}", resume_label="Resuming on active sandbox",
    ),
    Stage(
        "waiting_t3", "Waiting for T3 Code Server", "Waiting for T3 Code Server", resumable=True,
        resume_label="Resuming on active sandbox",
    ),
    Stage(
        "starting_thread", "Starting agent thread", "Starting agent thread", resumable=True,
        resume_label="Resuming on active sandbox",
    ),
)


def validate_stages(stages: tuple[Stage, ...]) -> None:
    """Raises ValueError for a duplicate status, a blank label, a missing or stray resume label, or a repo label without `{repo}`."""
    seen: set[str] = set()
    for entry in stages:
        if entry.status in seen:
            raise ValueError(f"duplicate launch stage status: {entry.status}")
        seen.add(entry.status)
        if not entry.step_label.strip() or not entry.progress_label.strip():
            raise ValueError(f"launch stage {entry.status} has a blank label")
        if entry.resumable != (entry.resume_label is not None):
            raise ValueError(f"launch stage {entry.status} needs a resume_label exactly when it is resumable")
        if entry.repo_progress_label is not None and "{repo}" not in entry.repo_progress_label:
            raise ValueError(f"launch stage {entry.status} repo_progress_label has no {{repo}} placeholder")


def stage(status: str) -> Stage:
    """Returns the stage declared for `status`; raises KeyError for a status that is not a pipeline stage."""
    for entry in STAGES:
        if entry.status == status:
            return entry
    raise KeyError(status)


def resumable_statuses() -> tuple[str, ...]:
    """Returns the statuses a failed Launch Request can resume from, in pipeline order."""
    return tuple(entry.status for entry in STAGES if entry.resumable)


def stage_follows(status: str | None, anchor: str) -> bool:
    """True when `status` is a pipeline stage declared after `anchor`; None and unknown statuses are False."""
    order = [entry.status for entry in STAGES]
    if status not in order or anchor not in order:
        return False
    return order.index(status) > order.index(anchor)


validate_stages(STAGES)
