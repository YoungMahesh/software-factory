"""FastAPI endpoints for the Decisions inbox and project-scoped decisions (ADR 0158)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from sandbox.config_store import CentralConfigStore, ConfigStoreError
from sandbox.decisions._models import (
    DECISION_KINDS,
    DECISION_STATES,
    DecisionBusyError,
    DecisionConflictError,
    DecisionError,
    DecisionEvidence,
    DecisionIntegrityError,
    DecisionLeakCheck,
    DecisionNotFoundError,
    DecisionStateError,
    DecisionValidationError,
    PendingDecision,
)
from sandbox.decisions._store import DecisionStore
from sandbox.env_store import resolve_gh_org, resolve_gh_token
from sandbox.projects._adoption import (
    planned_resources_summary,
    resolve_adoption_plan,
    compose_adoption_text,
)
from sandbox.projects._comparison import ComparisonError
from sandbox.projects._comparison_store import ComparisonStore
from sandbox.projects._filing import build_deps
from sandbox.projects._leak_guard import check_issue
from sandbox.projects._manifest import (
    ProjectManifestError,
    ProjectManifestStore,
    validate_repo_name,
)
from sandbox.projects._proposal_issue import compose_issue, filing_repository
from sandbox.projects._record_store import default_project_record_store
from sandbox.projects._registry import load_registry

router = APIRouter(tags=["decisions"])


class DecisionEvidencePayload(BaseModel):
    label: str
    detail: str | None = None
    url: str | None = None


class DecisionLeakCheckView(BaseModel):
    passed: bool
    refusals: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class DecisionView(BaseModel):
    id: str
    kind: str
    subject: str
    repo: str | None = None
    title: str
    exact_text: str
    sha256: str
    sha256_valid: bool
    who_may_answer: str
    state: str
    created_at: str
    answered_at: str | None = None
    answered_by: str | None = None
    answer: dict[str, Any] | None = None
    evidence: list[DecisionEvidencePayload] = Field(default_factory=list)
    leak_check: DecisionLeakCheckView | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class CreateDecisionPayload(BaseModel):
    kind: str
    repo: str | None = None
    subject: str | None = None
    title: str | None = None
    exact_text: str | None = None
    who_may_answer: str = "operator"
    features: list[str] = Field(default_factory=list)
    signup_emails: list[str] = Field(default_factory=list)
    signup_open: bool | None = None
    proposal_id: str | None = None
    evidence: list[DecisionEvidencePayload] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class AnswerDecisionPayload(BaseModel):
    decision: Literal["approved", "declined"]
    expected_sha256: str
    note: str | None = None


def to_decision_view(record: PendingDecision) -> DecisionView:
    return DecisionView(
        id=record.id,
        kind=record.kind,
        subject=record.subject,
        repo=record.repo,
        title=record.title,
        exact_text=record.exact_text,
        sha256=record.sha256,
        sha256_valid=record.text_matches_sha256,
        who_may_answer=record.who_may_answer,
        state=record.state,
        created_at=record.created_at,
        answered_at=record.answered_at,
        answered_by=record.answered_by,
        answer=record.answer,
        evidence=[
            DecisionEvidencePayload(label=item.label, detail=item.detail, url=item.url) for item in record.evidence
        ],
        leak_check=(
            DecisionLeakCheckView(
                passed=record.leak_check.passed,
                refusals=list(record.leak_check.refusals),
                warnings=list(record.leak_check.warnings),
                notes=list(record.leak_check.notes),
            )
            if record.leak_check is not None
            else None
        ),
        details=dict(record.details),
    )


def _stores() -> tuple[str, str, CentralConfigStore | None, DecisionStore]:
    owner, token = resolve_gh_org() or "", resolve_gh_token() or ""
    config = CentralConfigStore(owner, token) if owner and token else None
    return owner, token, config, DecisionStore(default_project_record_store())


def _http_for_decision_error(exc: Exception) -> HTTPException:
    if isinstance(exc, DecisionNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, (DecisionIntegrityError, DecisionStateError, DecisionConflictError)):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, DecisionBusyError):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if isinstance(exc, (DecisionValidationError, DecisionError, ValueError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, ConfigStoreError):
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Decision store request failed ({type(exc).__name__}).",
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Unexpected decision error.",
    )


def _create_proposal_decision(
    owner: str,
    token: str,
    config: CentralConfigStore,
    decisions: DecisionStore,
    payload: CreateDecisionPayload,
) -> PendingDecision:
    if not payload.repo or not payload.proposal_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Absorption proposal decisions require 'repo' and 'proposal_id'.",
        )
    repo = validate_repo_name(payload.repo)
    _, stored = ComparisonStore(decisions.store).read(repo)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No Comparison is saved for '{repo}'.",
        )
    proposal = next((p for p in stored.view().proposals if p.id == payload.proposal_id), None)
    if proposal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Proposal '{payload.proposal_id}' was not found for '{repo}'.",
        )
    registry = load_registry()
    repository = filing_repository(registry)
    issue = compose_issue(proposal, repository)
    filing = build_deps(owner, repo, token, repository, config)
    result = check_issue(
        issue,
        repo=repo,
        org=owner,
        factory_repository=repository,
        sources=filing.sources,
    )
    if not result.passed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "message": "Proposal did not pass the leak check; edit the proposal in the private report first.",
                "refusals": [f"[{f.rule}] {f.message}" for f in result.refusals],
            },
        )
    leak_check = DecisionLeakCheck(
        passed=True,
        refusals=(),
        warnings=tuple(f"[{f.rule}] {f.message}" for f in result.warnings),
        notes=tuple(result.notes),
    )
    evidence = [
        DecisionEvidence(
            label=f"Comparison commit {stored.latest.compared_commit[:12]}",
            detail=f"Area: {proposal.area}, criterion: {proposal.criterion}",
        ),
        DecisionEvidence(
            label=f"Target public repository {repository}",
            detail="Leak check passed",
        ),
    ]
    return decisions.create(
        kind="absorption-proposal",
        subject=f"{repo}/{proposal.id}",
        repo=repo,
        title=f"File Absorption Proposal: {proposal.title}",
        exact_text=issue.text,
        evidence=evidence,
        leak_check=leak_check,
        details={
            "proposal_id": proposal.id,
            "target_repository": repository,
            "area": proposal.area,
        },
        known_secrets=(token,),
    )


@router.get("/api/decisions", response_model=list[DecisionView])
def list_decisions(
    state: str | None = Query(None, description="Filter by pending, approved, or declined"),
    repo: str | None = Query(None, description="Filter by bare repository name"),
    kind: str | None = Query(None, description="Filter by decision kind"),
) -> list[DecisionView]:
    if state is not None and state not in DECISION_STATES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid state '{state}'.")
    if kind is not None and kind not in DECISION_KINDS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid kind '{kind}'.")
    clean_repo: str | None = None
    if repo is not None:
        try:
            clean_repo = validate_repo_name(repo)
        except ProjectManifestError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from None
    _, _, _, decisions = _stores()
    try:
        items = decisions.list_all(state=state, repo=clean_repo, kind=kind)
    except (ConfigStoreError, DecisionError) as exc:
        raise _http_for_decision_error(exc) from None
    return [to_decision_view(item) for item in items]


@router.get("/api/decisions/{decision_id}", response_model=DecisionView)
def get_decision(decision_id: str) -> DecisionView:
    _, _, _, decisions = _stores()
    try:
        _, item = decisions.read(decision_id)
    except (ConfigStoreError, DecisionError) as exc:
        raise _http_for_decision_error(exc) from None
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Decision '{decision_id}' was not found.",
        )
    return to_decision_view(item)


@router.post("/api/decisions", response_model=DecisionView, status_code=status.HTTP_201_CREATED)
def create_decision(payload: CreateDecisionPayload) -> DecisionView:
    owner, token, config, decisions = _stores()
    try:
        if payload.kind == "absorption-proposal":
            if config is None:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="The Central Config Store is not configured.",
                )
            return to_decision_view(_create_proposal_decision(owner, token, config, decisions, payload))
        if payload.kind == "project-feature-adoption":
            if not payload.repo:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Feature adoption decisions require 'repo'.",
                )
            if not owner:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="GitHub access is not configured.",
                )
            repo = validate_repo_name(payload.repo)
            _, manifest = ProjectManifestStore(decisions.store).read(repo)
            if manifest is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Project '{repo}' is not connected.",
                )
            registry = load_registry()
            plan = resolve_adoption_plan(
                repo,
                payload.features,
                registry,
                already_adopted=manifest.features,
                signup_emails=payload.signup_emails,
            )
            exact_text = compose_adoption_text(
                owner=owner,
                plan=plan,
                registry=registry,
                signup_open=payload.signup_open,
            )
            signup_open = payload.signup_open is False or (payload.signup_open is None and bool(payload.signup_emails))
            evidence = [DecisionEvidence(label=e.label, detail=e.detail, url=e.url) for e in payload.evidence]
            created = decisions.create(
                kind="project-feature-adoption",
                subject=repo,
                repo=repo,
                title=payload.title or f"Adopt Factory Features for {repo}",
                exact_text=exact_text,
                who_may_answer=payload.who_may_answer,
                evidence=evidence,
                details={
                    "features": list(plan.all_features),
                    "requested_features": list(plan.requested_features),
                    "dependencies": list(plan.dependencies),
                    "provisionable_features": list(plan.provisionable_features),
                    "signup_emails": list(plan.signup_emails),
                    "signup_open": not signup_open,
                    "resources": planned_resources_summary(plan),
                },
                known_secrets=(token,),
            )
            return to_decision_view(created)

        if payload.kind not in DECISION_KINDS:
            raise DecisionValidationError(f"Unsupported decision kind {payload.kind!r}.")
        created = decisions.create(
            kind=payload.kind,
            subject=payload.subject or (payload.repo or ""),
            repo=payload.repo,
            title=payload.title or payload.kind,
            exact_text=payload.exact_text or "",
            who_may_answer=payload.who_may_answer,
            evidence=[DecisionEvidence(label=e.label, detail=e.detail, url=e.url) for e in payload.evidence],
            details=payload.details,
            known_secrets=(token,),
        )
        return to_decision_view(created)
    except HTTPException:
        raise
    except (
        ConfigStoreError,
        DecisionError,
        ProjectManifestError,
        ComparisonError,
        ValueError,
    ) as exc:
        raise _http_for_decision_error(exc) from None


@router.post("/api/decisions/{decision_id}/answer", response_model=DecisionView)
def answer_decision(decision_id: str, payload: AnswerDecisionPayload) -> DecisionView:
    _, token, _, decisions = _stores()
    try:
        _, existing = decisions.read(decision_id)
        if existing is None:
            raise DecisionNotFoundError(f"Decision '{decision_id}' was not found.")
        answer_payload: dict[str, Any] = {}
        if existing.kind == "project-feature-adoption":
            for key in (
                "features",
                "signup_emails",
                "signup_open",
                "provisionable_features",
            ):
                if key in existing.details:
                    answer_payload[key] = existing.details[key]
        updated = decisions.answer(
            decision_id,
            decision=payload.decision,
            expected_sha256=payload.expected_sha256,
            answered_by="operator",
            answer_payload=answer_payload,
            note=payload.note,
            known_secrets=(token,),
        )
        return to_decision_view(updated)
    except (ConfigStoreError, DecisionError, ValueError) as exc:
        raise _http_for_decision_error(exc) from None
