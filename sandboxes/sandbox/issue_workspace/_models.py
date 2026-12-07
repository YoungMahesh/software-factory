"""Issue workspace contracts for direct Issue reads and verification sessions."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from sandbox.automations._models import ModelSelection

VerificationState = Literal[
    "queued",
    "preparing",
    "verifying",
    "awaiting_answers",
    "ready",
    "needs_decision",
    "quota_blocked",
    "failed",
    "cancelled",
]
FailureStage = Literal["preparation", "execution"]
Recommendation = Literal["valid", "close", "update"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class IssueDependency(BaseModel):
    """One GitHub Issue relationship shown as context on the issue page."""

    repo: str
    number: int
    title: str
    url: str
    state: str


class IssueDetail(BaseModel):
    """A single Issue read independently of Inbox eligibility or the retained graph."""

    repo: str
    number: int
    title: str
    body: str
    state: str
    labels: list[str] = Field(default_factory=list)
    url: str
    updated_at: str
    fingerprint: str
    blocked_by: list[IssueDependency] = Field(default_factory=list)
    blocking: list[IssueDependency] = Field(default_factory=list)
    dependencies_known: bool = True
    dependency_error: str | None = None
    fetched_at: str


class IssueWorkspaceError(Exception):
    """Base class for issue workspace failures translated by the HTTP adapter."""


class IssueNotFound(IssueWorkspaceError):
    """The Issue does not exist, is a pull request, or is not readable."""


class IssueAccessDenied(IssueWorkspaceError):
    """The repository or Issue is outside the operator's access boundary."""


class IssueUnavailable(IssueWorkspaceError):
    """GitHub could not complete the read."""


class InvalidModel(IssueWorkspaceError):
    """The selected Provider/model/Sign-in is not available for automation."""


class SessionNotFound(IssueWorkspaceError):
    """No Issue Verification Session has this identity."""


class SessionConflict(ValueError):
    """The session changed while a caller held an older view of it."""


class PreparationError(IssueWorkspaceError):
    """The latest-main checkout or its dependency bootstrap failed."""


class IssueVersion(BaseModel):
    """The exact Issue content a verification session assessed."""

    title: str
    body: str
    labels: list[str] = Field(default_factory=list)
    fingerprint: str
    updated_at: str


class VerificationBaseline(BaseModel):
    """The latest remote main commit checked out for one verification session."""

    ref: str = "refs/heads/main"
    commit: str
    verified_at: str


class VerificationEvidence(BaseModel):
    """One file or code reference supporting the recommendation."""

    file: str
    lines: str | None = None
    code: str | None = None
    note: str | None = None


class VerificationQuestion(BaseModel):
    """An agent question retained for the later Q&A rounds (answers are not enabled here)."""

    id: str
    round: int = 1
    text: str
    recommended_answer: str
    state: Literal["pending", "answered"] = "pending"
    answer: dict | None = None


class VerificationResult(BaseModel):
    """The model's findings for the recorded Issue version and main commit."""

    recommendation: Recommendation
    summary: str
    evidence: list[VerificationEvidence] = Field(min_length=1)
    proposed_title: str | None = None
    proposed_body: str | None = None
    close_comment: str | None = None
    questions: list[VerificationQuestion] = Field(default_factory=list)


class VerificationSession(BaseModel):
    """Durable Issue Verification Session state, independent of Automation Runs."""

    id: str
    repo: str
    number: int
    state: VerificationState = "queued"
    issue_version: IssueVersion
    baseline: VerificationBaseline | None = None
    model: ModelSelection
    findings: VerificationResult | None = None
    questions: list[VerificationQuestion] = Field(default_factory=list)
    image_digest: str | None = None
    error: str | None = None
    failure_stage: FailureStage | None = None
    created_at: str = Field(default_factory=now_iso)
    updated_at: str = Field(default_factory=now_iso)
    claimed_at: str | None = None
    verified_at: str | None = None
    finished_at: str | None = None
    deadline_at: str | None = None


class SessionProgress(BaseModel):
    """Session plus linked execution/publication placeholders that S6/S7 extend."""

    session: VerificationSession
    run: dict | None = None
    publication: dict | None = None
