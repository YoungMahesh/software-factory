"""Repository authorization, Issue detail reads, and verification session use cases."""

from __future__ import annotations

import uuid

from sandbox.automations._models import ModelSelection, resolve_catalog_repository

from ._github import read_issue_detail
from ._implementation import start_implementation
from ._implementation_progress import read_implementation_progress
from ._models import (
    ActionName,
    ActionOutcome,
    InvalidModel,
    IssueAccessDenied,
    IssueDetail,
    IssueUnavailable,
    IssueVersion,
    SessionConflict,
    SessionProgress,
    VerificationSession,
)
from ._store import BLOCKING_STATES, IssueWorkspaceStore


class IssueWorkspaceService:
    """Reads one Issue and owns its durable verification session for a dashboard operator.

    The Repository Catalog is the repository-access boundary, so a cross-repository
    context Issue is readable when its repository is catalogued. Outside repositories
    and factory infrastructure repositories are denied by the shared resolver.
    """

    def __init__(
        self,
        catalog,
        allowed_org: str | None,
        github,
        *,
        store: IssueWorkspaceStore | None = None,
        model_catalog=None,
        sign_in_ready=None,
        baseline_factory=None,
    ):
        self.catalog = catalog
        self.allowed_org = allowed_org
        self.github = github
        self.store = store
        self.model_catalog = model_catalog
        self.sign_in_ready = sign_in_ready
        self._baseline_factory = baseline_factory or _default_baseline

    def repository(self, raw: str) -> str:
        try:
            repo, _ = resolve_catalog_repository(
                self.catalog, raw, allowed_org=self.allowed_org
            )
        except ValueError as error:
            raise IssueAccessDenied(str(error)) from None
        return repo

    def issue(self, raw_repo: str, number: int) -> IssueDetail:
        if number < 1:
            raise ValueError("Issue number must be positive")
        repo = self.repository(raw_repo)
        if self.github is None:
            raise IssueUnavailable("GitHub issue access is not configured.")
        return read_issue_detail(self.github, repo, number)

    def start_session(
        self, raw_repo: str, number: int, model: dict | ModelSelection
    ) -> VerificationSession:
        if number < 1:
            raise ValueError("Issue number must be positive")
        if self.store is None:
            raise IssueUnavailable("Issue verification storage is not configured.")
        selection = self._valid_model(model)
        repo = self.repository(raw_repo)
        if self.store is None:
            raise IssueUnavailable("Issue verification storage is not configured.")
        existing = self.store.latest(repo, number)
        if existing is not None and existing.state in BLOCKING_STATES:
            return existing
        # A ready, failed, paused, or cancelled session is history: re-verification
        # creates a new session so its reviewed baseline and answers are preserved.
        if self.github is None:
            raise IssueUnavailable("GitHub issue access is not configured.")
        detail = read_issue_detail(self.github, repo, number)
        session = VerificationSession(
            id=uuid.uuid4().hex,
            repo=detail.repo,
            number=detail.number,
            state="queued",
            issue_version=IssueVersion(
                title=detail.title,
                body=detail.body,
                labels=detail.labels,
                fingerprint=detail.fingerprint,
                updated_at=detail.updated_at,
            ),
            model=selection,
        )
        saved, _created = self.store.create_or_active(session)
        return saved

    def active_session(self, raw_repo: str, number: int) -> VerificationSession | None:
        """Return the latest saved session for the Issue, including ready history."""
        if number < 1:
            raise ValueError("Issue number must be positive")
        repo = self.repository(raw_repo)
        if self.store is None:
            raise IssueUnavailable("Issue verification storage is not configured.")
        session = self.store.latest(repo, number)
        if session is None:
            return None
        # The list route is also the page's reload path; include the durable
        # action receipts so a confirmed update survives leaving the page.
        return self.session(session.id)

    def answer_round(
        self, session_id: str, round_index: int, answers: list[dict]
    ) -> VerificationSession:
        if self.store is None:
            raise IssueUnavailable("Issue verification storage is not configured.")
        if round_index < 1:
            raise SessionConflict("The verification round is stale")
        return self.store.submit_answers(session_id, round_index, answers)

    def ask_question(self, session_id: str, text: str) -> VerificationSession:
        if self.store is None:
            raise IssueUnavailable("Issue verification storage is not configured.")
        return self.store.ask_question(session_id, text)

    def session(self, session_id: str) -> VerificationSession:
        if self.store is None:
            raise IssueUnavailable("Issue verification storage is not configured.")
        session = self.store.require(session_id)
        try:
            receipts = self.store.receipts(session_id)
        except Exception as error:
            raise IssueUnavailable(str(error)) from None
        return session.model_copy(update={"action_receipts": receipts})

    def apply_action(
        self,
        session_id: str,
        action: ActionName,
        expected_version: str,
        *,
        comment: str | None = None,
        title: str | None = None,
        body: str | None = None,
    ) -> ActionOutcome:
        """Apply one reviewed Close/Update after an explicit authenticated request."""
        from ._actions import apply_reviewed_action

        return apply_reviewed_action(
            self,
            session_id,
            action,
            expected_version,
            comment=comment,
            title=title,
            body=body,
        )

    def implement(
        self,
        session_id: str,
        orchestrator: dict,
        subagent: dict,
        brief: str | None = None,
    ) -> SessionProgress:
        return start_implementation(self, session_id, orchestrator, subagent, brief)

    def progress(self, session_id: str) -> SessionProgress:
        session = self.session(session_id)
        if session.run_id:
            return read_implementation_progress(self, session)
        return SessionProgress(session=session)

    def _valid_model(self, model: dict | ModelSelection) -> ModelSelection:
        try:
            selection = (
                model
                if isinstance(model, ModelSelection)
                else ModelSelection.model_validate(model)
            )
        except ValueError:
            raise InvalidModel(
                "Select a supported Provider, model, and Sign-in."
            ) from None
        if not selection.sign_in_id.strip() or not selection.model.strip():
            raise InvalidModel("Select a supported Provider, model, and Sign-in.")
        choices = self._catalog()
        choice = next(
            (
                row
                for row in choices
                if str(row.get("provider")) == selection.provider
                and str(row.get("model")) == selection.model
            ),
            None,
        )
        if choice is None:
            raise InvalidModel(
                f"The selected model is not available for {selection.provider}."
            )
        option_key = choice.get("option_key")
        allowed = {str(value) for value in choice.get("options") or []}
        if option_key in selection.options and allowed:
            if str(selection.options[option_key]) not in allowed:
                raise InvalidModel("The selected reasoning option is not supported.")
        if any(isinstance(value, (dict, list)) for value in selection.options.values()):
            raise InvalidModel("Model options must be scalar values.")
        if self.sign_in_ready is None:
            raise IssueUnavailable("Provider Sign-in readiness is not configured.")
        try:
            ready = self.sign_in_ready(selection.provider, selection.sign_in_id)
        except Exception:
            raise IssueUnavailable(
                "The selected Provider Sign-in could not be checked."
            ) from None
        if not ready:
            raise InvalidModel("The selected Provider Sign-in is not ready.")
        return selection

    def _catalog(self) -> list[dict]:
        try:
            if self.model_catalog is not None:
                return list(self.model_catalog())
            from sandbox.agent_config._core import load_default

            return list(load_default()["t3"]["models"])
        except Exception:
            raise IssueUnavailable(
                "The Provider model catalog is unavailable."
            ) from None


def _default_baseline(root_dir):
    from sandbox.host_config import github_token

    from ._baseline import GitBaseline

    return GitBaseline(root_dir, token_resolver=github_token)


__all__ = ["IssueWorkspaceService"]
