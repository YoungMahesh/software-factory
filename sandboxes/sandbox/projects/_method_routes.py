"""Read-only Project method endpoints: the workflow steps, diagram, and packaged skill."""

from __future__ import annotations

from fastapi import APIRouter

from sandbox.projects._method import skill_payload, workflow_payload

router = APIRouter(tags=["projects"])


@router.get("/api/projects/workflow")
def get_project_workflow() -> dict:
    return workflow_payload()


@router.get("/api/projects/skill")
def get_connect_project_skill() -> dict:
    return skill_payload()
