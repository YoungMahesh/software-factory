"""Run-scoped Orchestrator and Subagent model role validation.

Shared Factory Settings supply defaults for scheduled work. A run may instead
carry an explicit pair of role selections; the pair is validated as a unit so a
half-selected run never reaches a worker.
"""

from __future__ import annotations

from typing import Callable

from ._models import ModelSelection


def role_pair(
    orchestrator: ModelSelection | None,
    subagent: ModelSelection | None,
    *,
    task=None,
) -> tuple[ModelSelection | None, ModelSelection | None]:
    """Resolve an explicit run pair, or fall back to the task's saved pair.

    Explicit selections are all-or-nothing. When neither is supplied the task's
    saved pair is used, and a half-saved task pair is rejected rather than
    guessed at.
    """
    if orchestrator is not None or subagent is not None:
        if orchestrator is None or subagent is None:
            raise ValueError("Choose both an Orchestrator Model and a Subagent Model")
        return orchestrator, subagent
    saved_orchestrator = getattr(task, "orchestrator", None)
    saved_subagent = getattr(task, "subagent", None)
    if (saved_orchestrator is None) != (saved_subagent is None):
        raise ValueError(
            "Saved Orchestrator and Subagent models must be configured together"
        )
    return saved_orchestrator, saved_subagent


def validate_selection(
    selection: ModelSelection | None,
    label: str,
    sign_in_ready: Callable[[str, str], bool] | None,
) -> None:
    """Reject an incomplete selection or one whose host Sign-in is not ready."""
    if selection is None:
        return
    if not selection.model.strip() or not selection.sign_in_id.strip():
        raise ValueError(f"{label} needs a model and a Provider Sign-in")
    if sign_in_ready is None or not sign_in_ready(
        selection.provider, selection.sign_in_id
    ):
        raise ValueError(f"{label} Provider Sign-in is unavailable")
