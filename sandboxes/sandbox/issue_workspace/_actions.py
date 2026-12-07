"""Reviewed Close/Update actions with freshness guards and durable receipts.

Analysis, Q&A, and verification never call this module. Only an explicit
authenticated action request can mutate GitHub, and every mutation is preceded by
an Issue/main freshness comparison against the reviewed session.
"""

from __future__ import annotations

import threading

from ._github import read_issue_current
from ._models import (
    ActionName,
    ActionOutcome,
    ActionReceipt,
    InvalidAction,
    IssueDetail,
    IssueUnavailable,
    PreparationError,
    SessionConflict,
    VerificationSession,
)

_CONFIRMED = {"closed", "update_applied"}
_UNCERTAIN = {"intent", "comment_posted", "needs_verification", "failed"}
_SAFE = (
    "GitHub could not confirm the action. The saved receipt was kept so a retry "
    "can reconcile before repeating any mutation."
)
_STALE_SESSION = (
    "This verification session is stale. Start a new verification session and "
    "review refreshed findings before applying an action."
)
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock(session_id: str) -> threading.Lock:
    """Serialize one session's actions in this process across request-scoped services."""
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(session_id, threading.Lock())


def apply_reviewed_action(
    service,
    session_id: str,
    action: ActionName,
    expected_version: str,
    *,
    comment: str | None = None,
    title: str | None = None,
    body: str | None = None,
) -> ActionOutcome:
    with _lock(session_id):
        return _apply(
            service, session_id, action, expected_version, comment, title, body
        )


def _apply(
    service,
    session_id: str,
    action: ActionName,
    expected_version: str,
    comment: str | None,
    title: str | None,
    body: str | None,
) -> ActionOutcome:
    store = service.store
    if store is None:
        raise IssueUnavailable("Issue verification storage is not configured.")
    session = store.require(session_id)
    repo = service.repository(session.repo)
    if action not in ("close", "update"):
        raise InvalidAction("Only a reviewed Close or Update action is supported.")
    if expected_version != session.issue_version.fingerprint:
        raise SessionConflict(
            "The reviewed Issue version is stale. Start a new verification session "
            "and review refreshed findings."
        )
    if (
        session.state != "ready"
        or session.continue_pending
        or session.pending_round is not None
        or any(round.state == "awaiting" for round in session.rounds)
    ):
        raise SessionConflict(
            "Reviewed actions require ready findings with no pending verification round."
        )
    if session.findings is None:
        raise SessionConflict("The session has no reviewed findings to apply.")
    if service.github is None:
        raise IssueUnavailable("GitHub issue access is not configured.")
    if session.baseline is None:
        raise IssueUnavailable("The reviewed main baseline is missing; verify again.")

    payload, marker = _payload(session, action, expected_version, comment, title, body)
    receipt = store.receipt(session.id, action, expected_version)
    if receipt is not None and receipt.state in _CONFIRMED:
        return ActionOutcome(
            action=action,
            receipt=receipt,
            applied=False,
            message="The reviewed action was already confirmed; no second GitHub mutation was made.",
        )

    current = read_issue_current(service.github, repo, session.number)
    receipt = _reconcile_confirmed(store, session, receipt, current, payload)
    if receipt is not None and receipt.state in _CONFIRMED:
        return ActionOutcome(
            action=action,
            receipt=receipt,
            applied=False,
            message="The reviewed action was already confirmed; no second GitHub mutation was made.",
        )

    if session.stale:
        reason = session.stale_reason or _STALE_SESSION
        if not reason.lower().startswith("this verification session is stale"):
            reason = f"This verification session is stale. {reason}"
        _keep_uncertain(store, receipt, reason)
        raise SessionConflict(reason)

    if current.fingerprint != session.issue_version.fingerprint:
        _mark_stale(
            store,
            session,
            receipt,
            "The Issue changed since this verification session reviewed it. Start a "
            "new verification session and review refreshed findings.",
        )
    main = _resolve_main(service, repo)
    if main != session.baseline.commit:
        _mark_stale(
            store,
            session,
            receipt,
            "The repository main branch changed since this verification session "
            "reviewed it. Start a new verification session and review refreshed findings.",
        )

    if action == "close":
        return _close(service, session, receipt, current, payload, marker)
    return _update(service, session, receipt, current, payload)


def _payload(
    session: VerificationSession,
    action: ActionName,
    expected_version: str,
    comment: str | None,
    title: str | None,
    body: str | None,
) -> tuple[dict[str, str], str | None]:
    if action == "close":
        explanation = comment if comment is not None else session.findings.close_comment
        if not explanation or not explanation.strip():
            raise InvalidAction("Close issue requires a reviewed closing explanation.")
        marker = (
            "<!-- software-factory-issue-action:"
            f"session={session.id};action=close;version={expected_version} -->"
        )
        return {"comment": explanation}, marker
    reviewed_title = title
    reviewed_body = body
    if reviewed_title is None and reviewed_body is None:
        reviewed_title = session.findings.proposed_title
        reviewed_body = session.findings.proposed_body
    if reviewed_title is None and reviewed_body is None:
        raise InvalidAction("Update issue requires a reviewed title or body.")
    if reviewed_title is not None and not reviewed_title.strip():
        raise InvalidAction("A reviewed Issue title must not be empty.")
    payload: dict[str, str] = {}
    if reviewed_title is not None:
        payload["title"] = reviewed_title
    if reviewed_body is not None:
        payload["body"] = reviewed_body
    return payload, None


def _reconcile_confirmed(
    store,
    session: VerificationSession,
    receipt: ActionReceipt | None,
    current: IssueDetail,
    payload: dict[str, str],
) -> ActionReceipt | None:
    """Turn an uncertain prior attempt into a confirmed receipt when possible."""
    if receipt is None or receipt.state not in _UNCERTAIN or receipt.state == "failed":
        return receipt
    if session.findings is None:
        return receipt
    if receipt.action == "update":
        if _matches(current, payload):
            return store.set_receipt_state(
                receipt.id,
                "update_applied",
                detail="The reviewed title/body were already present on the Issue.",
            )
        return receipt
    if current.state == "closed" and receipt.state == "comment_posted":
        return store.set_receipt_state(
            receipt.id,
            "closed",
            detail="The closing comment and the closed Issue were already confirmed.",
        )
    return receipt


def _resolve_main(service, repo: str) -> str:
    try:
        factory = service._baseline_factory
        return factory(service.store.db_path.parent).resolve(repo)
    except PreparationError as error:
        raise IssueUnavailable(
            f"The latest main branch could not be resolved: {error}"
        ) from None
    except Exception:
        raise IssueUnavailable(
            "The latest main branch could not be resolved."
        ) from None


def _close(
    service,
    session: VerificationSession,
    receipt: ActionReceipt | None,
    current: IssueDetail,
    payload: dict[str, str],
    marker: str | None,
) -> ActionOutcome:
    store = service.store
    receipt, _created = store.begin_receipt(
        session.id, "close", session.issue_version.fingerprint, payload, marker
    )
    marker = receipt.marker or marker
    if receipt.state != "comment_posted":
        receipt = _ensure_close_comment(
            service, session, receipt, payload["comment"], marker
        )
    if current.state != "closed":
        try:
            service.github.close_issue(session.repo, session.number)
        except Exception:
            try:
                after = read_issue_current(service.github, session.repo, session.number)
            except Exception:
                store.set_receipt_state(
                    receipt.id,
                    "needs_verification",
                    detail="closing comment posted; Issue closure is unconfirmed",
                )
                raise IssueUnavailable(_SAFE) from None
            if after.state != "closed":
                partial = store.set_receipt_state(
                    receipt.id,
                    "comment_posted",
                    detail="closing comment posted; Issue closure was not confirmed",
                )
                return ActionOutcome(
                    action="close",
                    receipt=partial,
                    applied=True,
                    partial=True,
                    message=(
                        "The closing comment was posted, but the Issue is still open. "
                        "Retry to reconcile the close without posting another comment."
                    ),
                )
    confirmed = store.set_receipt_state(
        receipt.id,
        "closed",
        detail="closing comment posted and the Issue is closed",
    )
    return ActionOutcome(
        action="close",
        receipt=confirmed,
        applied=True,
        message="Issue closed with the reviewed explanation.",
    )


def _ensure_close_comment(
    service,
    session: VerificationSession,
    receipt: ActionReceipt,
    explanation: str,
    marker: str | None,
) -> ActionReceipt:
    store = service.store
    try:
        comments = service.github.list_issue_comments(session.repo, session.number)
    except Exception:
        store.set_receipt_state(
            receipt.id,
            "needs_verification",
            detail="closing comment history could not be read",
        )
        raise IssueUnavailable(_SAFE) from None
    if any(marker in str(row.get("body") or "") for row in comments):
        return store.set_receipt_state(
            receipt.id,
            "comment_posted",
            detail="the stable closing comment marker already exists",
        )
    body = f"{explanation.rstrip()}\n\n{marker}"
    try:
        service.github.post_issue_comment(session.repo, session.number, body)
    except Exception as error:
        status = getattr(error, "status_code", None)
        if isinstance(status, int) and 400 <= status < 500:
            store.set_receipt_state(
                receipt.id,
                "failed",
                detail="GitHub rejected the closing comment",
            )
            raise IssueUnavailable(
                "GitHub did not accept the closing comment."
            ) from None
        try:
            comments = service.github.list_issue_comments(session.repo, session.number)
        except Exception:
            store.set_receipt_state(
                receipt.id,
                "needs_verification",
                detail="closing comment result is unconfirmed",
            )
            raise IssueUnavailable(_SAFE) from None
        if not any(marker in str(row.get("body") or "") for row in comments):
            store.set_receipt_state(
                receipt.id,
                "needs_verification",
                detail="closing comment was not found after an uncertain response",
            )
            raise IssueUnavailable(_SAFE) from None
    return store.set_receipt_state(
        receipt.id,
        "comment_posted",
        detail="the closing comment marker is confirmed",
    )


def _update(
    service,
    session: VerificationSession,
    receipt: ActionReceipt | None,
    current: IssueDetail,
    payload: dict[str, str],
) -> ActionOutcome:
    store = service.store
    changes = {
        key: value for key, value in payload.items() if getattr(current, key) != value
    }
    if not changes:
        if receipt is not None and _matches(current, payload):
            receipt, _created = store.begin_receipt(
                session.id, "update", session.issue_version.fingerprint, payload, None
            )
            applied = store.set_receipt_state(
                receipt.id,
                "update_applied",
                detail="the reviewed title/body were already present",
            )
            return ActionOutcome(
                action="update",
                receipt=applied,
                applied=False,
                message="The reviewed title/body were already present; no mutation was repeated.",
            )
        raise InvalidAction(
            "The reviewed update does not change the Issue title or body."
        )
    receipt, _created = store.begin_receipt(
        session.id, "update", session.issue_version.fingerprint, payload, None
    )
    try:
        row = service.github.update_issue(session.repo, session.number, **changes)
    except Exception:
        return _reconcile_update_failure(service, session, receipt, payload)
    if not _matches(row, payload):
        try:
            row = read_issue_current(service.github, session.repo, session.number)
        except Exception:
            store.set_receipt_state(
                receipt.id,
                "needs_verification",
                detail="Issue update response could not be confirmed",
            )
            raise IssueUnavailable(_SAFE) from None
        if not _matches(row, payload):
            store.set_receipt_state(
                receipt.id,
                "failed",
                detail="GitHub did not apply the reviewed title/body",
            )
            raise IssueUnavailable(
                "GitHub did not apply the reviewed Issue update; no change was confirmed."
            )
    confirmed = store.set_receipt_state(
        receipt.id,
        "update_applied",
        detail="the reviewed title/body are confirmed on the Issue",
    )
    return ActionOutcome(
        action="update",
        receipt=confirmed,
        applied=True,
        message="The reviewed Issue title/body were applied.",
    )


def _reconcile_update_failure(
    service,
    session: VerificationSession,
    receipt: ActionReceipt,
    payload: dict[str, str],
) -> ActionOutcome:
    store = service.store
    try:
        after = read_issue_current(service.github, session.repo, session.number)
    except Exception:
        store.set_receipt_state(
            receipt.id,
            "needs_verification",
            detail="Issue update result could not be confirmed",
        )
        raise IssueUnavailable(_SAFE) from None
    if _matches(after, payload):
        confirmed = store.set_receipt_state(
            receipt.id,
            "update_applied",
            detail="the reviewed title/body were confirmed after an uncertain response",
        )
        return ActionOutcome(
            action="update",
            receipt=confirmed,
            applied=True,
            message="The reviewed Issue title/body were applied.",
        )
    if after.fingerprint != session.issue_version.fingerprint:
        reason = (
            "The Issue changed while the reviewed update was being applied. The "
            "saved action did not overwrite that content; start a new verification "
            "session and review refreshed findings."
        )
        _mark_stale(store, session, receipt, reason)
    store.set_receipt_state(
        receipt.id,
        "failed",
        detail="GitHub did not apply the reviewed title/body",
    )
    raise IssueUnavailable(
        "GitHub did not apply the reviewed Issue update; no change was confirmed."
    )


def _matches(current, payload: dict[str, str]) -> bool:
    if isinstance(current, dict):
        return all(current.get(key) == value for key, value in payload.items())
    return all(getattr(current, key) == value for key, value in payload.items())


def _mark_stale(
    store, session: VerificationSession, receipt: ActionReceipt | None, reason: str
) -> None:
    store.mark_stale(session.id, reason)
    _keep_uncertain(store, receipt, reason)
    raise SessionConflict(reason)


def _keep_uncertain(store, receipt: ActionReceipt | None, reason: str) -> None:
    if receipt is not None and receipt.state not in _CONFIRMED:
        store.set_receipt_state(receipt.id, "needs_verification", detail=reason[:2000])
