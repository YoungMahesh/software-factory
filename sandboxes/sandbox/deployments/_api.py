"""Authenticated deployment routes. Their state and dispatch never depend on Factory Backend."""

import os

from fastapi import APIRouter, HTTPException
import modal

from ._state import DeploymentClient
from sandbox.dashboard_self_deploy import DashboardDeployRecord, DashboardDeployPayload, DashboardDeployConflictError
from ._configuration import APP_NAME, configuration, deployment_client_kwargs
from ._source import resolve_main
from sandbox._deployment_forwarding import forward_deployment, uses_host_deployment_backend

router = APIRouter(tags=["dashboard-deploy"])


def store():
    return DeploymentClient(lambda operation, args, kwargs:
        modal.Function.from_name(APP_NAME, "deployment_state_operation", **deployment_client_kwargs()).remote(
            operation, args, kwargs
        ))


def enqueue(payload=None):
    try:
        values = configuration()
        commit = resolve_main(values)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(503, str(exc)) from exc
    database = store()
    try:
        record = database.jobs("dashboard").create()
        record = database.jobs("dashboard").update(record.deploy_id, commit=commit, commit_short=commit[:7])
        modal.Function.from_name(APP_NAME, "run_dashboard_deploy", **deployment_client_kwargs()).spawn(record.deploy_id)
    except DashboardDeployConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except Exception:
        if "record" in locals():
            database.jobs("dashboard").fail_dispatch(record.deploy_id)
        raise
    return record


@router.post("/api/dashboard/deploy", response_model=DashboardDeployRecord, status_code=202)
def trigger(payload: DashboardDeployPayload | None = None):
    if uses_host_deployment_backend():
        return forward_deployment("/api/dashboard/deploy", method="POST", payload=payload.model_dump() if payload else {})
    # The public Factory Backend retains these paths as a forwarding interface.
    if os.environ.get("DEPLOYMENT_BACKEND_MODE") != "1":
        return modal.Function.from_name(APP_NAME, "queue_dashboard_deploy", **deployment_client_kwargs()).remote()
    return enqueue(payload)


@router.get("/api/dashboard/deploy")
def latest():
    if uses_host_deployment_backend():
        return forward_deployment("/api/dashboard/deploy")
    return {"deploy": store().jobs("dashboard").latest()}


@router.get("/api/dashboard/deploy/{deploy_id}", response_model=DashboardDeployRecord)
def get(deploy_id: str):
    if uses_host_deployment_backend():
        return forward_deployment(f"/api/dashboard/deploy/{deploy_id}")
    record = store().jobs("dashboard").get(deploy_id)
    if record is None:
        raise HTTPException(404, "Deployment not found")
    return record


@router.post("/api/dashboard/deploy/{deploy_id}/retry", response_model=DashboardDeployRecord, status_code=202)
def retry(deploy_id: str):
    if uses_host_deployment_backend():
        return forward_deployment(f"/api/dashboard/deploy/{deploy_id}/retry", method="POST")
    try:
        record = store().retry_dashboard(deploy_id)
    except (ValueError, DashboardDeployConflictError) as exc:
        raise HTTPException(409, str(exc)) from exc
    try:
        modal.Function.from_name(APP_NAME, "run_dashboard_deploy", **deployment_client_kwargs()).spawn(record.deploy_id)
    except Exception:
        store().jobs("dashboard").fail_dispatch(record.deploy_id)
        raise
    return record
