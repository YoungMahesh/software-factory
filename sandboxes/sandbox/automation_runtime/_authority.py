"""Verify that every direct T3 child honours a run-scoped Subagent Model.

The compiled instruction asks the orchestrator for this target, but T3
`delegate_task` still inherits the caller's model unless `target` is passed.
The shell projection is the enforcement seam: a child that reports a different
provider, model, or selected option is rejected instead of silently reported as
successful.
"""

from __future__ import annotations

from typing import Any

_TERMINAL_BLOCKED = {"failed", "cancelled", "interrupted"}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _threads(shell: Any) -> list[dict[str, Any]]:
    if isinstance(shell, dict) and isinstance(shell.get("threads"), list):
        return [row for row in shell["threads"] if isinstance(row, dict)]
    snapshot = _mapping(shell).get("snapshot")
    if isinstance(snapshot, dict) and isinstance(snapshot.get("threads"), list):
        return [row for row in snapshot["threads"] if isinstance(row, dict)]
    return []


def _is_direct_child(thread: dict[str, Any], parent_id: str) -> bool:
    lineage = _mapping(thread.get("lineage"))
    return (
        _text(lineage.get("parentThreadId")) == parent_id
        and _text(lineage.get("relationshipToParent")) == "subagent"
    )


def _options(value: Any) -> dict[str, Any]:
    """Normalize T3's record or Array<{id,value}> option wire shapes."""
    if isinstance(value, dict):
        return {str(key): item for key, item in value.items()}
    if isinstance(value, list):
        return {
            str(row["id"]): row.get("value")
            for row in value
            if isinstance(row, dict) and isinstance(row.get("id"), str)
        }
    return {}


def _identity(thread: dict[str, Any]) -> tuple[str, str]:
    selection = _mapping(thread.get("modelSelection"))
    instance = _text(thread.get("providerInstanceId")) or _text(
        selection.get("instanceId")
    )
    model = _text(selection.get("model")) or _text(selection.get("modelId"))
    return instance, model


def _value(selection: Any, *names: str, default: Any = None) -> Any:
    if isinstance(selection, dict):
        for name in names:
            if name in selection:
                return selection[name]
        return default
    for name in names:
        if hasattr(selection, name):
            return getattr(selection, name)
    return default


def target(selection: Any) -> dict[str, Any]:
    """The exact T3 selection shape expected for a run-scoped Subagent Model."""
    return {
        "instanceId": _text(_value(selection, "instanceId", "instance_id")),
        "model": _text(_value(selection, "model")),
        "options": _options(_value(selection, "options", default={})),
    }


def delegate_target(selection: Any) -> dict[str, Any]:
    """Convert a T3 ModelSelection into the `delegate_task.target` wire shape."""
    selected = target(selection)
    result: dict[str, Any] = {
        "providerInstanceId": selected["instanceId"],
        "model": selected["model"],
    }
    if selected["options"]:
        result["options"] = selected["options"]
    return result


def subagent_issue(shell: Any, parent_id: str, expected: Any) -> tuple[str, str] | None:
    """Return a stop status and detail for a violating direct child, or None.

    A reported mismatch is a rejection, never a resolved value: the run must not
    continue as though the selected Subagent Model had been used. Provider-native
    children are rejected outright because the run-scoped policy is a direct T3
    child on the selected target.
    """
    expected_target = target(expected)
    instance_wanted = expected_target["instanceId"]
    model_wanted = expected_target["model"]
    options_wanted = expected_target["options"]
    for thread in _threads(shell):
        if _text(thread.get("id")) == parent_id or not _is_direct_child(
            thread, parent_id
        ):
            continue
        if _text(thread.get("creationSource")) == "provider":
            return (
                "failed",
                "T3 created a provider-native subagent for a run that selected a direct "
                "T3 Subagent Model; no substitution was made",
            )
        instance, model = _identity(thread)
        if (
            not instance
            or not model
            or instance != instance_wanted
            or model != model_wanted
        ):
            actual = f"{instance or 'unknown'}/{model or 'unknown'}"
            return (
                "failed",
                f"T3 created a direct subagent on {actual} but this run selected "
                f"{instance_wanted}/{model_wanted}; no substitution was made",
            )
        reported = _options(_mapping(thread.get("modelSelection")).get("options"))
        if any(reported.get(key) != value for key, value in options_wanted.items()):
            return (
                "failed",
                "T3 created a direct subagent without the run-selected options; "
                "no substitution was made",
            )
        failure = _text(thread.get("lastErrorClass"))
        if failure == "usage_limit":
            return (
                "quota_blocked",
                "The selected subagent exhausted its quota; work is preserved and "
                "no substitution was made",
            )
        code = _text(thread.get("lastErrorCode")).casefold()
        if _text(thread.get("status")) in _TERMINAL_BLOCKED and (
            failure in {"authentication", "permission_error"}
            or code in {"provider_unavailable", "model_unavailable"}
        ):
            return (
                "needs_decision",
                "The selected subagent cannot run on its Provider/model; work is "
                "preserved and no substitution was made",
            )
    return None


def role_selection_stop(credentials: Any, run: Any) -> tuple[str, str] | None:
    """Pause for an operator when a run-selected role is unusable, never substitute."""
    for label, entry in (
        ("Orchestrator Model", getattr(run, "orchestrator", None)),
        ("Subagent Model", getattr(run, "subagent", None)),
    ):
        if entry is None:
            continue
        try:
            credentials.selection(entry)
        except (KeyError, ValueError):
            return (
                "needs_decision",
                f"The run-selected {label} Provider Sign-in is unavailable; "
                "no substitution was made",
            )
        if credentials.quota_key(entry) in getattr(credentials, "exhausted_quotas", set()):
            return (
                "quota_blocked",
                f"The run-selected {label} Provider Sign-in is quota-blocked; "
                "work is preserved and no substitution was made",
            )
    return None


def shell_subagent_issue(
    container: Any, run: Any, thread_id: str | None, credentials: Any, *, strict: bool
) -> tuple[str, str] | None:
    """Read the T3 shell and report a direct child that violates the run selection."""
    if getattr(run, "subagent", None) is None:
        return None
    if not thread_id:
        return (
            "needs_verification",
            "The orchestrator thread is unknown; direct subagent model authority "
            "could not be verified",
        )
    try:
        shell = container.threads()
    except Exception as exc:
        if strict:
            return (
                "needs_verification",
                "Direct subagent model authority could not be read: "
                f"{type(exc).__name__}",
            )
        return None
    try:
        expected = credentials.selection(run.subagent)
    except (KeyError, ValueError):
        return (
            "needs_decision",
            "The run-selected Subagent Model Provider Sign-in is unavailable; "
            "no substitution was made",
        )
    return subagent_issue(shell, thread_id, expected)
