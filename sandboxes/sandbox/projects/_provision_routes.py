"""The scriptable direct-provision route, kept out of the main Projects router for its line budget."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from sandbox.config_store import CentralConfigStore, ConfigStoreError
from sandbox.decisions import DecisionError
from sandbox.projects._manifest import (
    ProjectManifestError,
    ProjectManifestStore,
    validate_repo_name,
)
from sandbox.projects._provision import ProvisionError, provision_project
from sandbox.projects._route_helpers import (
    ProjectProvisionView,
    ProjectResourceOutcomeView,
    http_for_project_error,
    resolve_github_context,
)
from sandbox.staging_env import StagingEnvError

router = APIRouter(tags=["projects"])


class ProjectProvisionDirectPayload(BaseModel):
    features: list[str]
    signup_emails: list[str] = Field(default_factory=list)
    signup_open: bool | None = None
    overwrite: bool = False
    rotate_auth_secret: bool = False


@router.post(
    "/api/projects/{repo}/provision-direct", response_model=ProjectProvisionView
)
def provision_project_direct(
    repo: str, payload: ProjectProvisionDirectPayload
) -> ProjectProvisionView:
    """The scriptable CLI path: provision named features after the command itself is the operator's approval."""
    try:
        clean = validate_repo_name(repo)
    except ProjectManifestError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    owner, token, records = resolve_github_context()
    manifests = ProjectManifestStore(records)
    try:
        stored, manifest = manifests.read(clean)
        if stored is None or manifest is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Project '{clean}' is not connected.",
            )
        report = provision_project(
            clean,
            payload.features,
            owner=owner,
            token=token,
            signup_emails=payload.signup_emails,
            signup_open=payload.signup_open,
            overwrite=payload.overwrite,
            rotate_auth_secret=payload.rotate_auth_secret,
            store=CentralConfigStore(owner, token),
            manifests=manifests,
        )
        return ProjectProvisionView(
            repo=report.repo,
            decision_id="",
            confirmed_features=list(payload.features),
            resource_plane_project=report.resource_plane_project,
            resources=[
                ProjectResourceOutcomeView(
                    feature=r.feature, kind=r.kind, name=r.name, created=r.created
                )
                for r in report.resources
            ],
            added_keys=list(report.merge.added),
            kept_keys=list(report.merge.kept),
            replaced_keys=list(report.merge.replaced),
            wrote_staging_env=report.wrote_staging_env,
        )
    except HTTPException:
        raise
    except (
        ConfigStoreError,
        DecisionError,
        ProjectManifestError,
        ProvisionError,
        StagingEnvError,
        ValueError,
    ) as exc:
        raise http_for_project_error(exc, secret_values=(token,)) from None
