"""Reconcile a resumed run against the original publication operation.

The trusted publisher's stable markers are the only reconciliation authority.
A published PR is never published again; a missing completion comment is the
only work a resume may perform.
"""

from __future__ import annotations

from sandbox.automations._models import issue_page_run, now_iso

from ._publication import finalize_completion_comment
from ._sink import RunSink


def _comment_confirmed(store, run_id: str) -> bool:
    try:
        receipt = store.get_comment_receipt(run_id)
    except Exception:
        return False
    return bool(receipt and receipt.get("state") == "commented")


def reconcile_original(sink: RunSink, run, fence):
    """Resolve the saved operation's PR first, then its completion comment."""
    target_id = getattr(run, "publication_id", None) or run.resume_of or run.id
    original = sink.store.get_run(target_id)
    receipt = sink.store.get_receipt(target_id)
    if not receipt:
        return None
    state = receipt.get("state")
    if state == "published":
        if issue_page_run(original):
            operation_id = original.publication_id or original.id
            if not _comment_confirmed(sink.store, operation_id):
                return finalize_completion_comment(
                    sink, run, fence, original, receipt
                )
            try:
                comment = sink.store.get_comment_receipt(operation_id)
            except Exception:
                comment = None
            if original.status != "completed":
                sink.store.update_run(
                    original.id,
                    status="completed",
                    pr_url=receipt.get("pr_url"),
                    comment_url=(comment or {}).get("comment_url"),
                    comment_state="commented",
                    error=None,
                    failed_stage=None,
                    finished_at=now_iso(),
                )
        return sink.finish(
            run,
            fence,
            "completed",
            pr_url=receipt.get("pr_url"),
            summary="Reconciled the original run's published pull request",
        )
    if state not in {"push_intent", "pr_intent", "needs_verification"}:
        return None
    result = sink.publisher()
    if original is None:
        return sink.finish(
            run,
            fence,
            "needs_verification",
            error="Original publication receipt cannot be reconciled",
        )
    guard = result.reconcile_publication(original)
    if not guard:
        if state == "push_intent":
            return None
        return sink.finish(
            run,
            fence,
            "needs_verification",
            error="Original publication remains uncertain; no new publication was attempted",
        )
    # The PR was created before the receipt could be confirmed. Persist the
    # confirmation before doing anything else, then continue to the comment.
    sink.store.receipt(target_id, "published", pr_url=guard)
    if issue_page_run(original):
        return finalize_completion_comment(
            sink,
            run,
            fence,
            original,
            {"state": "published", "pr_url": guard},
        )
    return sink.finish(
        run,
        fence,
        "completed",
        pr_url=guard,
        summary="Reconciled the original run's pull request",
    )
