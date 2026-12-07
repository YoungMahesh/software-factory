"""Declared Deployment Backend job kinds (ADR 0151).

``DEPLOY_KINDS`` is the table: one entry per kind of job. Record classes stay in each kind's module,
because they are the persisted and API contracts.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel

from sandbox.dashboard_self_deploy import DashboardDeployRecord
from sandbox.docs_deploy import DocsDeployRecord
from sandbox.resources_deploy import ResourcesDeployRecord

DISPATCH_FAILURE = "Worker could not be dispatched"


@dataclass(frozen=True)
class DeployKind:
    """One kind of deploy job."""

    name: str
    prefix: str  # identifier prefix before the hyphen: "dash" gives "dash-<12 hex>"
    record: type[BaseModel]


DEPLOY_KINDS: tuple[DeployKind, ...] = (
    DeployKind(name="dashboard", prefix="dash", record=DashboardDeployRecord),
    DeployKind(name="docs", prefix="docs", record=DocsDeployRecord),
    DeployKind(name="resources", prefix="res", record=ResourcesDeployRecord),
)


def _validate(kinds: tuple[DeployKind, ...]) -> None:
    """Fails at import when the table is inconsistent (ADR 0148 decision 3)."""
    for field in ("name", "prefix"):
        values = [getattr(kind, field) for kind in kinds]
        if len(set(values)) != len(values):
            raise ValueError(f"Deploy kinds must have unique {field}: {values}")


_validate(DEPLOY_KINDS)
KINDS_BY_NAME: dict[str, DeployKind] = {kind.name: kind for kind in DEPLOY_KINDS}


def kind(name: str) -> DeployKind:
    try:
        return KINDS_BY_NAME[name]
    except KeyError as exc:
        raise ValueError(f"Unknown deploy kind: {name}") from exc
