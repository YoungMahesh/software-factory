"""Authenticated Test Run API."""
from __future__ import annotations
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ConfigDict

from sandbox._auth import check_authentication
from sandbox.apps._store import get_default_store
from ._artifacts import ArtifactStore, MEDIA_TYPES
from ._prerequisites import PrerequisiteChecker
from ._registry import COMPONENTS, PREREQUISITES
from ._store import TestRunStore


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateBody(StrictModel):
    component: str
    suite: str
    client_request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class ClaimBody(StrictModel):
    worker_id: str
    lease_seconds: int = Field(default=60, ge=10, le=3600)
    runner_image: str


class HeartbeatBody(StrictModel):
    worker_id: str
    stage: str | None = None
    stage_message: str | None = None
    stages: list[dict[str, Any]] = Field(default_factory=list)


class FinishBody(StrictModel):
    worker_id: str
    outcome: str
    report: dict[str, Any] | None = None
    artifacts: list[str] = Field(default_factory=list)
    error: str | None = None


def create_router(*, store=None, prerequisite_checks=None, artifact_store=None, factory_store=None):
    factory = factory_store or get_default_store()
    run_store = store or TestRunStore(factory.database)
    checker = PrerequisiteChecker(factory, prerequisite_checks)
    artifacts = artifact_store or ArtifactStore(factory.root_dir)
    router = APIRouter(prefix="/api/testing", tags=["testing"], dependencies=[Depends(check_authentication)])

    @router.get("/components")
    def components():
        output=[]
        for component in COMPONENTS:
            suites=[]
            for suite in component.suites:
                checks=[checker.check(key) for key in suite.prerequisites]
                suites.append({**suite.__dict__, "prerequisites": checks, "can_start": all(item["status"]=="ready" for item in checks)})
            output.append({"id":component.id,"label":component.label,"suites":suites})
        return {"components":output}

    @router.get("/runs")
    def list_runs(component: str | None = None, limit: int = 50):
        if not 1 <= limit <= 200: raise HTTPException(422, "limit must be between 1 and 200")
        return {"runs":run_store.list(component,limit)}

    @router.post("/runs")
    def create(body: CreateBody):
        previous=run_store.get_by_request_id(body.client_request_id)
        if previous: return JSONResponse(previous, status_code=200)
        component=next((item for item in COMPONENTS if item.id==body.component),None)
        suite=next((item for item in component.suites if item.id==body.suite),None) if component else None
        if not suite: raise HTTPException(404,"Unknown component or suite")
        checks=[checker.check(key) for key in suite.prerequisites]
        unmet=[item for item in checks if item["status"]!="ready"]
        if unmet: raise HTTPException(412,{"missing":unmet})
        result, disposition=run_store.create(body.component,body.suite,body.client_request_id)
        if disposition=="conflict": raise HTTPException(409,{"active_run":result["conflict"]})
        return JSONResponse(result, status_code=200 if disposition=="existing" else 201)

    @router.get("/runs/{run_id}")
    def get_run(run_id: str):
        run=run_store.get(run_id)
        if not run: raise HTTPException(404,"Run not found")
        return run

    @router.post("/runs/{run_id}/cancel")
    def cancel(run_id: str):
        run=run_store.cancel(run_id)
        if not run: raise HTTPException(404,"Run not found")
        return run

    @router.delete("/runs/{run_id}")
    def delete(run_id: str):
        try: run=run_store.delete(run_id)
        except RuntimeError as exc: raise HTTPException(409,str(exc))
        if not run: raise HTTPException(404,"Run not found")
        artifacts.delete(run_id)
        return {"deleted":True}

    @router.get("/runs/{run_id}/artifacts/{name:path}")
    def artifact(run_id: str,name: str):
        run=run_store.get(run_id)
        if not run or name not in run["artifacts"]: raise HTTPException(404,"Artifact not found")
        path=artifacts.path(run_id,name)
        if path is None or not path.is_file(): raise HTTPException(404,"Artifact not found")
        return FileResponse(path,media_type=MEDIA_TYPES[name])

    @router.post("/worker/claim")
    def claim(body: ClaimBody):
        run=run_store.claim(body.worker_id,body.lease_seconds,body.runner_image)
        return run

    @router.post("/runs/{run_id}/heartbeat")
    def heartbeat(run_id: str,body: HeartbeatBody):
        result=run_store.heartbeat(run_id,body.worker_id,body.model_dump())
        if result is None: raise HTTPException(409,"Stale worker")
        return result

    @router.post("/runs/{run_id}/finish")
    def finish(run_id: str,body: FinishBody):
        if body.outcome not in {"passed","failed","error","cancelled","timed_out","interrupted"}: raise HTTPException(422,"Invalid outcome")
        if any(name not in MEDIA_TYPES for name in body.artifacts): raise HTTPException(422,"Unknown artifact name")
        run=run_store.get(run_id)
        if not run or run["status"]!="running" or run["worker_id"]!=body.worker_id: raise HTTPException(409,"Run already finished or stale worker")
        suite=next(s for c in COMPONENTS for s in c.suites if c.id==run["component"] and s.id==run["suite"])
        try: result=run_store.finish(run_id,body.worker_id,body.model_dump(),suite.required_stages,suite.required_artifacts)
        except ValueError as exc: raise HTTPException(422,str(exc))
        if result is None: raise HTTPException(409,"Run already finished or stale worker")
        return result

    return router
