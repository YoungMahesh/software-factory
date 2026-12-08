"""One selection rule for the Orchestration Spec's model catalog.

Automation Runs and Issue Verification Sessions choose from the same effective
``t3.models`` catalog. This module owns the rule that decides whether a
Provider/model/Sign-in choice is usable, so both pages accept and reject the
same choices. Each caller translates :class:`SelectionError` into its own error
type, which keeps the HTTP contract and the existing operator messages.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ._models import ModelSelection

Catalog = Callable[[], Sequence[Mapping[str, Any]]]
SignInReady = Callable[[str, str], bool]

MISSING = "missing"
MODEL_UNAVAILABLE = "model_unavailable"
OPTION_UNSUPPORTED = "option_unsupported"
OPTIONS_NOT_SCALAR = "options_not_scalar"
SIGN_IN_NOT_CONFIGURED = "sign_in_not_configured"
SIGN_IN_UNCHECKED = "sign_in_unchecked"
SIGN_IN_NOT_READY = "sign_in_not_ready"


def _message(problem: str, *, provider: str = "", label: str | None = None) -> str:
    if problem == MISSING:
        if label:
            return f"{label} needs a model and a Provider Sign-in"
        return "Select a supported Provider, model, and Sign-in."
    if problem == MODEL_UNAVAILABLE:
        return f"The selected model is not available for {provider}."
    if problem == OPTION_UNSUPPORTED:
        return "The selected reasoning option is not supported."
    if problem == OPTIONS_NOT_SCALAR:
        return "Model options must be scalar values."
    if problem == SIGN_IN_NOT_CONFIGURED:
        if label:
            return f"{label} Provider Sign-in is unavailable"
        return "Provider Sign-in readiness is not configured."
    if problem == SIGN_IN_UNCHECKED:
        if label:
            return f"{label} Provider Sign-in is unavailable"
        return "The selected Provider Sign-in could not be checked."
    if label:
        return f"{label} Provider Sign-in is unavailable"
    return "The selected Provider Sign-in is not ready."


class SelectionError(ValueError):
    """A rejected Model Selection with a stable code for caller translation."""

    def __init__(
        self, problem: str, *, provider: str = "", label: str | None = None
    ) -> None:
        self.problem = problem
        self.provider = provider
        self.label = label
        super().__init__(_message(problem, provider=provider, label=label))


def default_catalog() -> list[dict]:
    """The Built-in Default ``t3.models`` when no Factory Store is composed."""
    from sandbox.agent_config._core import load_default

    return list(load_default()["t3"]["models"])


def validate_selection(
    selection: ModelSelection,
    *,
    catalog: Catalog,
    sign_in_ready: SignInReady | None,
    label: str | None = None,
) -> None:
    """Reject a selection the effective catalog and saved Sign-ins do not support."""
    if not selection.model.strip() or not selection.sign_in_id.strip():
        raise SelectionError(MISSING, label=label)
    choice = next(
        (
            row
            for row in catalog()
            if str(row.get("provider")) == selection.provider
            and str(row.get("model")) == selection.model
        ),
        None,
    )
    if choice is None:
        raise SelectionError(MODEL_UNAVAILABLE, provider=selection.provider)
    if any(isinstance(value, (dict, list)) for value in selection.options.values()):
        raise SelectionError(OPTIONS_NOT_SCALAR)
    option_key = str(choice.get("option_key") or "")
    allowed = {str(value) for value in choice.get("options") or []}
    for key, value in selection.options.items():
        if (
            not option_key
            or not allowed
            or str(key) != option_key
            or str(value) not in allowed
        ):
            raise SelectionError(OPTION_UNSUPPORTED, provider=selection.provider)
    if sign_in_ready is None:
        raise SelectionError(SIGN_IN_NOT_CONFIGURED, label=label)
    try:
        ready = sign_in_ready(selection.provider, selection.sign_in_id)
    except Exception:
        # A readiness dependency that fails must never authorize the selection.
        raise SelectionError(SIGN_IN_UNCHECKED, label=label) from None
    if not ready:
        raise SelectionError(SIGN_IN_NOT_READY, label=label)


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
