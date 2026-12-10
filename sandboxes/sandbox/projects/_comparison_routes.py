"""Project Comparison actions served by the Factory Backend (Decline, Defer, and File)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from sandbox.config_store import ConfigStoreError
from sandbox.apps._store import get_default_store
from sandbox.decisions import DecisionError, DecisionStore
from sandbox.projects._comparison import (
    ComparisonError,
    DecisionRefusedError,
    Proposal,
    valid_issue_url,
)
from sandbox.projects._comparison_store import ComparisonStore
from sandbox.projects._filing import build_deps
from sandbox.projects._record_store import default_project_record_store
from sandbox.projects._leak_guard import check_issue
from sandbox.projects._manifest import ProjectManifestError, validate_repo_name
from sandbox.projects._proposal_issue import LABELS, compose_issue, filing_repository
from sandbox.projects._registry import load_registry
from sandbox.projects._route_helpers import (
    http_for_project_error,
    resolve_github_context,
)

router = APIRouter(tags=["projects"])


class ComparisonDecisionPayload(BaseModel):
    decision: Literal["declined", "deferred"]


class ComparisonFilePayload(BaseModel):
    confirm: str | None = None
    decision_id: str | None = None
    record_filed: str | None = None


def _repo(repo: str) -> str:
    try:
        return validate_repo_name(repo)
    except ProjectManifestError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None


def _find(stored, repo: str, proposal_id: str) -> Proposal:
    if stored is None:
        raise ComparisonError(f"No Comparison is saved for '{repo}'. Save one first.")
    for proposal in stored.view().proposals:
        if proposal.id == proposal_id:
            return proposal
    raise ComparisonError(
        f"'{proposal_id}' is not a proposal in the latest Comparison of '{repo}'."
    )


@router.post("/api/projects/{repo}/comparison/{proposal_id}/decision")
def decide_comparison_proposal(
    repo: str, proposal_id: str, payload: ComparisonDecisionPayload
) -> dict:
    clean = _repo(repo)
    _, token, records = resolve_github_context()
    try:
        written = ComparisonStore(records).record_decision(
            clean, proposal_id, payload.decision
        )
        return {
            "repo": clean,
            "proposal_id": proposal_id,
            "status": payload.decision,
            "recorded": written is not None,
        }
    except (ConfigStoreError, ComparisonError, ValueError) as exc:
        raise http_for_project_error(exc, secret_values=(token,)) from None


@router.post("/api/projects/{repo}/comparison/{proposal_id}/file")
def file_comparison_proposal(
    repo: str, proposal_id: str, payload: ComparisonFilePayload
) -> dict:
    clean = _repo(repo)
    owner, token, records = resolve_github_context()
    store = ComparisonStore(records)
    try:
        _, stored = store.read(clean)
        proposal = _find(stored, clean, proposal_id)
        current = stored.decisions.get(proposal.id) if stored else None
        if current and current.status == "filed":
            raise DecisionRefusedError(
                f"Proposal '{proposal.id}' is already filed as {current.issue_url}."
            )
        if current and current.status == "declined":
            raise DecisionRefusedError(
                f"Proposal '{proposal.id}' was declined. Reopen it with `compare decide {proposal.id} deferred` before filing it."
            )
        registry = load_registry()
        repository = filing_repository(registry)
        if payload.record_filed:
            if payload.confirm or payload.decision_id:
                raise ComparisonError(
                    "record_filed cannot be combined with confirm or decision_id."
                )
            link = payload.record_filed
            if not valid_issue_url(link) or not link.lower().startswith(
                f"https://github.com/{repository.lower()}/issues/"
            ):
                raise ComparisonError(
                    f"record_filed must be an issue URL on {repository}."
                )
            written = store.record_decision(clean, proposal.id, "filed", link)
            return {
                "repo": clean,
                "proposal_id": proposal.id,
                "issue_url": link,
                "recorded": written is not None,
            }

        issue = compose_issue(proposal, repository)
        if payload.decision_id is not None:
            DecisionStore(get_default_store().database).require_approved(
                payload.decision_id,
                expected_kind="absorption-proposal",
                expected_repo=clean,
                expected_text=issue.text,
                expected_sha256=payload.confirm,
            )
        elif payload.confirm is None or payload.confirm.strip().lower() != issue.sha256:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Read the exact text and confirm its sha256 before filing.",
            )
        config = default_project_record_store()
        filing = build_deps(owner, clean, token, repository, config)
        result = check_issue(
            issue,
            repo=clean,
            org=owner,
            factory_repository=repository,
            sources=filing.sources,
        )
        if not result.passed:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "message": "The proposal did not pass the leak check.",
                    "refusals": [f"[{f.rule}] {f.message}" for f in result.refusals],
                },
            )
        link = filing.create_issue(repository, issue.title, issue.body, LABELS)
        try:
            store.record_decision(clean, proposal.id, "filed", link)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"The issue WAS created at {link}, but recording it failed ({type(exc).__name__}). Do not file again.",
            ) from exc
        return {
            "repo": clean,
            "proposal_id": proposal.id,
            "issue_url": link,
            "recorded": True,
        }
    except HTTPException:
        raise
    except (
        ConfigStoreError,
        DecisionError,
        ComparisonError,
        ProjectManifestError,
        ValueError,
    ) as exc:
        raise http_for_project_error(exc, secret_values=(token,)) from None
