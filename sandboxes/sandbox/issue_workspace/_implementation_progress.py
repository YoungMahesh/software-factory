"""Project a linked implementation Automation Run onto its verification session."""

from __future__ import annotations

from typing import Any

from ._models import (
    IssueUnavailable,
    SessionConflict,
    SessionProgress,
    VerificationSession,
)

_ACTIVE_STATES = {
    "queued": "implementing",
    "preparing": "implementing",
    "running": "implementing",
    "awaiting_input": "implementing",
    "cancel_requested": "implementing",
    "checking": "checking",
    "publishing": "publishing",
    "completed": "completed",
    "no_change": "completed",
    "partial": "partial",
    "cancelled": "cancelled",
    "needs_decision": "needs_decision",
    "quota_blocked": "quota_blocked",
    "failed": "failed",
    "timed_out": "failed",
    "interrupted": "failed",
    "missed": "failed",
    "skipped": "failed",
    "needs_verification": "failed",
}

_RUN_FIELDS = (
    "id",
    "task_id",
    "task_revision",
    "source",
    "status",
    "started_at",
    "finished_at",
    "deadline_at",
    "error",
    "summary",
    "pr_url",
    "publication_id",
    "verification",
    "comment_url",
    "comment_state",
    "failed_stage",
    "pending_inputs",
    "input_answers",
    "awaiting_input_since",
    "remaining_seconds",
    "continue_pending",
    "logs",
    "orchestration",
    "orchestrator",
    "subagent",
    "issue_authorized",
    "source_session_id",
    "attempts",
    "base_commit",
    "branch",
    "thread_id",
)


def session_state_for_run(status: str) -> str:
    """Map every run status to the durable session-level lifecycle."""
    return _ACTIVE_STATES.get(status, "failed")


def project_run(run) -> dict[str, Any]:
    """The dashboard-safe run projection, including its orchestration snapshot."""
    data = run.model_dump(mode="json")
    return {key: data.get(key) for key in _RUN_FIELDS}


def read_implementation_progress(
    service, session: VerificationSession
) -> SessionProgress:
    """Read the linked run; a storage/status read failure is not a run failure."""
    run_id = session.run_id
    if not run_id:
        return SessionProgress(session=session)
    try:
        run = service.store.automations.get_run(run_id)
    except Exception:
        raise IssueUnavailable(
            "The implementation run status could not be read; the last known session "
            "state is unchanged"
        ) from None
    if run is None:
        raise IssueUnavailable(
            "The linked implementation run could not be found; the last known session "
            "state is unchanged"
        )
    mapped = session_state_for_run(run.status)
    if mapped != session.state:
        try:
            session = service.store.update_session(session.id, state=mapped)
        except SessionConflict:
            session = service.session(session.id)
        except Exception:
            # A confirmation write failure must not turn readable run progress into
            # a transport error; the next poll retries the durable mapping.
            pass
    identity = run.publication_id or run_id
    try:
        publication = (
            service.store.automations.get_receipt(run_id)
            or service.store.automations.get_receipt(identity)
        )
    except Exception:
        publication = None
    try:
        comment = service.store.automations.get_comment_receipt(identity)
    except Exception:
        comment = None
    if publication or comment or run.comment_state:
        publication = {
            **(publication or {}),
            "comment_state": (comment or {}).get("state") or run.comment_state,
            "comment_id": (comment or {}).get("comment_id"),
            "comment_url": (comment or {}).get("comment_url") or run.comment_url,
        }
    return SessionProgress(
        session=session,
        run=project_run(run),
        publication=publication,
    )
