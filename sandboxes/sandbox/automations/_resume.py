"""Resume an Automation Run while preserving explicit issue-page authority."""

from __future__ import annotations


def resume_run(service, run_id: str):
    """Queue one resume run, or only the missing comment step for a partial publication."""
    run = service._run(run_id)
    if run.status not in (
        "partial",
        "quota_blocked",
        "interrupted",
        "failed",
        "timed_out",
        "needs_verification",
    ):
        raise ValueError(f"Run in {run.status} state cannot be resumed")
    if (
        run.status in ("failed", "timed_out")
        and not run.base_commit
        and not service.store.get_receipt(run.publication_id or run_id)
    ):
        raise ValueError(
            f"Run in {run.status} state has no preserved workspace or publication receipt to resume"
        )
    snapshot = service.store.get_run_snapshot(run_id)
    if snapshot is None:
        raise KeyError(run_id)
    if run.issue is None:
        return service.store.create_run(
            snapshot,
            "resume",
            resume_of=run_id,
            orchestrator=run.orchestrator,
            subagent=run.subagent,
            publication_id=run.publication_id or run.id,
        )
    if service.github is None:
        raise ValueError(
            "GitHub issue access is unavailable; the issue run cannot be resumed safely"
        )
    issue_page = bool(run.issue_authorized or run.source_session_id)
    receipt = service.store.get_receipt(run.publication_id or run_id)
    comment_only = bool(issue_page and receipt and receipt.get("state") == "published")
    current_issue = run.issue
    if not comment_only:
        current_issue = service.github.issue_snapshot(
            snapshot, run.issue.number, authorized=issue_page
        )
        if current_issue.status != "ready":
            raise ValueError(
                "The selected issue is no longer ready; review its blockers and ready-for-agent label"
            )
        if current_issue.fingerprint != run.issue.fingerprint:
            raise ValueError(
                "Issue specification changed; review the updated issue and start a new run"
            )
        guarded = service.github.open_pr_guard(snapshot, issue=current_issue)
        if guarded:
            raise ValueError(
                "An existing automation pull request must be reconciled before resuming this issue"
            )
    resumed, existing, proposal = service.store.claim_issue_run(
        snapshot,
        current_issue,
        source="resume",
        resume_of=run_id,
        orchestrator=run.orchestrator,
        subagent=run.subagent,
        source_session_id=run.source_session_id,
        issue_authorized=run.issue_authorized,
        verification_context=run.verification_context,
        publication_id=run.publication_id or run.id,
        allow_open_proposal=comment_only,
    )
    if existing:
        return existing
    if proposal:
        raise ValueError("An automation pull request is already open for this issue")
    return resumed
