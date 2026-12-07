"""Explicit issue-page implementation dispatch with reviewed-action guards.

This module owns the decision to turn a ready Issue Verification Session into a
normal Automation Run. It re-reads the reviewed Issue, resolves remote main
again, checks the repository runtime, honours the existing per-Issue claim, and
then links one run back to the session. It never publishes and never edits the
Inbox eligibility rules.
"""

from __future__ import annotations

import json
from typing import Any

from sandbox.automations._models import Blocker, IssueSnapshot, ModelSelection, Task
from sandbox.automations._selection import role_pair

from ._implementation_progress import read_implementation_progress
from ._models import (
    ImplementationBlocked,
    InvalidModel,
    IssueDetail,
    IssueUnavailable,
    PreparationError,
    SessionConflict,
    SessionProgress,
    VerificationSession,
)


def start_implementation(
    service,
    session_id: str,
    orchestrator: dict | ModelSelection | None,
    subagent: dict | ModelSelection | None,
    brief: str | None = None,
) -> SessionProgress:
    """Authorize and dispatch one implementation run for a ready session."""
    session = service.session(session_id)
    if session.run_id:
        return read_implementation_progress(service, session)
    if session.state != "ready" or session.findings is None or _pending_round(session):
        raise SessionConflict(
            "Verification clarification is not complete; finish every question round "
            "before implementing this Issue"
        )
    selected_orchestrator, selected_subagent = _validated_roles(
        service, orchestrator, subagent
    )
    repo = service.repository(session.repo)
    settings = _runtime_settings(service, repo)
    if service.github is None:
        raise IssueUnavailable("GitHub issue access is not configured.")
    detail = service.issue(repo, session.number)
    _assert_issue_current(session, detail)
    _assert_main_current(service, session)
    issue = _issue_snapshot(detail)
    _assert_no_open_pr(service, settings, issue)
    context = _implementation_context(session, detail, brief)
    task = _implementation_task(
        settings,
        session,
        selected_orchestrator,
        selected_subagent,
        context,
        _implementation_prompt(session, brief),
    )
    run, existing, proposal = service.store.automations.claim_issue_run(
        task,
        issue,
        orchestrator=selected_orchestrator,
        subagent=selected_subagent,
        source_session_id=session.id,
        issue_authorized=True,
        verification_context=context,
    )
    if existing is not None:
        if existing.source_session_id != session.id:
            raise ImplementationBlocked(
                "An automation run already exists for this Issue; no second run was started"
            )
        return _link_run(service, session, existing.id)
    if proposal is not None:
        raise ImplementationBlocked(
            "An automation pull request is already open for this Issue"
        )
    if run is None:
        raise ImplementationBlocked("The Issue implementation claim was not acquired")
    return _link_run(service, session, run.id)


def _pending_round(session: VerificationSession) -> bool:
    return any(round_.state in {"pending", "awaiting"} for round_ in session.rounds)


def _selection(value: dict | ModelSelection | None) -> ModelSelection:
    try:
        if isinstance(value, ModelSelection):
            return value
        return ModelSelection.model_validate(value)
    except (TypeError, ValueError):
        raise InvalidModel("Select a supported Provider, model, and Sign-in.") from None


def _validated_roles(
    service,
    orchestrator: dict | ModelSelection | None,
    subagent: dict | ModelSelection | None,
) -> tuple[ModelSelection, ModelSelection]:
    try:
        pair = role_pair(_selection(orchestrator), _selection(subagent))
    except ValueError as error:
        raise InvalidModel(str(error)) from None
    selected_orchestrator, selected_subagent = pair
    if selected_orchestrator is None or selected_subagent is None:
        raise InvalidModel("Choose both an Orchestrator Model and a Subagent Model")
    service._valid_model(selected_orchestrator)
    service._valid_model(selected_subagent)
    return selected_orchestrator, selected_subagent


def _runtime_settings(service, repo: str) -> Task:
    task = service.store.automations.repository_task(repo)
    if task is None:
        raise ImplementationBlocked(
            "Save automation settings for this repository before implementing an Issue"
        )
    if not task.readiness.ready or not task.image_digest:
        detail = (task.readiness.detail or "the runtime has not been checked").strip()
        raise ImplementationBlocked(
            "The repository automation runtime is not ready: "
            f"{detail}. Run the repository runtime check and try again"
        )
    if not task.required_checks:
        raise ImplementationBlocked(
            "Repository automation settings declare no required checks. Add at least "
            "one required verification command in Repository settings before "
            "implementing an Issue; the agent's own verification commands are not used."
        )
    return task


def _assert_issue_current(session: VerificationSession, detail: IssueDetail) -> None:
    if detail.fingerprint != session.issue_version.fingerprint:
        raise ImplementationBlocked(
            "The Issue changed since it was verified; verify the updated Issue before implementing"
        )
    if detail.state != "open":
        raise ImplementationBlocked(
            "This Issue is closed; only an open Issue can be implemented"
        )
    if not detail.dependencies_known:
        raise ImplementationBlocked(
            "GitHub's native blocking dependencies could not be verified; verify the Issue "
            "again before implementing"
        )
    unresolved = [
        dependency
        for dependency in detail.blocked_by
        if dependency.state.casefold() != "closed"
    ]
    if unresolved:
        numbers = ", ".join(f"#{item.number}" for item in unresolved)
        raise ImplementationBlocked(
            f"Resolve the blocking dependencies before implementing: {numbers}"
        )


def _assert_main_current(service, session: VerificationSession) -> None:
    if session.baseline is None:
        raise ImplementationBlocked(
            "The verification session has no recorded main baseline; verify the Issue again"
        )
    try:
        factory = service._baseline_factory
        current = factory(service.store.db_path.parent).resolve(session.repo)
    except PreparationError as error:
        raise IssueUnavailable(f"Latest main could not be resolved: {error}") from None
    except Exception:
        raise IssueUnavailable(
            "Latest main could not be resolved; no implementation run was started"
        ) from None
    if current != session.baseline.commit:
        raise ImplementationBlocked(
            "Main changed since verification; verify the Issue again against the new main commit"
        )


def _issue_snapshot(detail: IssueDetail) -> IssueSnapshot:
    return IssueSnapshot(
        repo=detail.repo,
        number=detail.number,
        title=detail.title,
        body=detail.body,
        url=detail.url,
        updated_at=detail.updated_at,
        fingerprint=detail.fingerprint,
        labels=list(detail.labels),
        blocked_by=[
            Blocker(
                number=item.number,
                title=item.title,
                url=item.url,
                state=item.state,
                repo=item.repo,
            )
            for item in detail.blocked_by
        ],
        blocked_reason=None,
        status="ready",
    )


def _assert_no_open_pr(service, task: Task, issue: IssueSnapshot) -> None:
    try:
        guarded = service.github.open_pr_guard(task, issue=issue)
    except Exception:
        raise IssueUnavailable(
            "Could not verify whether an automation pull request is already open; "
            "no implementation run was started"
        ) from None
    if guarded == "needs_verification":
        raise ImplementationBlocked(
            "An existing automation pull request needs reconciliation before implementing"
        )
    if guarded:
        raise ImplementationBlocked(
            "An automation pull request is already open for this Issue"
        )


def _implementation_context(
    session: VerificationSession, detail: IssueDetail, brief: str | None
) -> dict[str, Any]:
    answered_rounds = [
        round_ for round_ in session.rounds if round_.state == "submitted"
    ]
    return {
        "source_session_id": session.id,
        "issue_authorized": True,
        "issue": detail.model_dump(mode="json"),
        "issue_version": session.issue_version.model_dump(mode="json"),
        "baseline": session.baseline.model_dump(mode="json")
        if session.baseline
        else None,
        "findings": session.findings.model_dump(mode="json")
        if session.findings
        else None,
        "rounds": [round_.model_dump(mode="json") for round_ in answered_rounds],
        "operator_questions": [
            item.model_dump(mode="json") for item in session.operator_questions
        ],
        "operator_brief": brief.strip()[:20000] if brief and brief.strip() else None,
    }


def _implementation_task(
    settings: Task,
    session: VerificationSession,
    orchestrator: ModelSelection,
    subagent: ModelSelection,
    context: dict[str, Any],
    prompt: str,
) -> Task:
    files = {
        **(settings.files or {}),
        "implementation.json": json.dumps(context, ensure_ascii=False, indent=2),
    }
    return settings.model_copy(
        update={
            "branch": "main",
            "prompt": prompt,
            "files": files,
            "models": [orchestrator],
            "orchestrator": orchestrator,
            "subagent": subagent,
            "issue_labels": [],
        }
    )


def _implementation_prompt(session: VerificationSession, brief: str | None) -> str:
    findings = session.findings
    lines = [
        f"Implement the reviewed GitHub Issue {session.repo}#{session.number}.",
        f"Issue title: {session.issue_version.title}",
        f"Reviewed main commit: {session.baseline.commit if session.baseline else 'unknown'}",
        f"Reviewed Issue fingerprint: {session.issue_version.fingerprint}",
        "",
        "This is an explicitly authorized issue-page implementation. The operator "
        "reviewed the findings and answers below. Stay within the Issue scope and the "
        "repository. Do not publish, merge, deploy, or edit GitHub; the Factory Host "
        "publishes only after independent verification.",
    ]
    if findings is not None:
        lines.extend(
            [
                "",
                f"Verification recommendation: {findings.recommendation}",
                f"Verification summary: {findings.summary}",
                "Verification evidence:",
            ]
        )
        for item in findings.evidence:
            reference = item.file + (f":{item.lines}" if item.lines else "")
            lines.append(f"- {reference}" + (f" — {item.note}" if item.note else ""))
    answered = [round_ for round_ in session.rounds if round_.state == "submitted"]
    for round_ in answered:
        lines.extend(["", f"Answered verification round {round_.index}:"])
        for question in round_.questions:
            answer = question.answer
            mode = "Yes" if answer and answer.mode == "yes" else "Custom Answer"
            lines.append(f"- Question: {question.text}")
            lines.append(f"  Recommended answer: {question.recommended_answer}")
            lines.append(f"  Operator answer ({mode}): {answer.text if answer else ''}")
    if session.operator_questions:
        lines.extend(["", "Operator questions and agent replies:"])
        for question in session.operator_questions:
            lines.append(f"- Operator: {question.text}")
            lines.append(f"  Agent: {question.reply or 'No reply recorded.'}")
    if brief and brief.strip():
        lines.extend(
            ["", "Additional operator implementation brief:", brief.strip()[:20000]]
        )
    lines.extend(
        [
            "",
            "The structured review context is in /state/task-inputs/implementation.json.",
            "Implement the Issue and report the final decision using the contract below. "
            "The host runs the repository's declared required checks; your own "
            "verification_commands are not used for publication.",
        ]
    )
    return "\n".join(lines)


def _link_run(service, session: VerificationSession, run_id: str) -> SessionProgress:
    updated = service.store.update_session(
        session.id,
        state="implementing",
        run_id=run_id,
        continue_pending=False,
        pending_round=None,
        pending_question_id=None,
        error=None,
        failure_stage=None,
        finished_at=None,
        deadline_at=None,
    )
    return read_implementation_progress(service, updated)
