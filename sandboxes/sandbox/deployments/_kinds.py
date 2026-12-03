"""Declared Deployment Backend job kinds and the one accessor that serves them (ADR 0151).

``DEPLOY_KINDS`` is the table: one entry per kind of job. Record and conflict classes stay in each kind's module,
because they are the persisted and API contracts. ``DeployJobs`` interprets the table for the JSON volume store.
The SQLite store and the Modal client expose the same six verbs through their own ``jobs(kind)``. The Modal
operation names are derived here, so the wire protocol stays the one the deployed functions already serve.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import uuid

from pydantic import BaseModel

from sandbox._deploy_state import create_deploy_job, get_deploy_job, get_latest_deploy_job, update_deploy_job
from sandbox.dashboard_self_deploy import DashboardDeployConflictError, DashboardDeployRecord
from sandbox.docs_deploy import DocsDeployConflictError, DocsDeployRecord
from sandbox.resources_deploy import ResourcesDeployConflictError, ResourcesDeployRecord

VERBS: tuple[str, ...] = ("create", "get", "latest", "update", "claim", "fail_dispatch")
DISPATCH_FAILURE = "Worker could not be dispatched"


@dataclass(frozen=True)
class DeployKind:
    """One kind of deploy job. ``name`` is also the fragment of its Modal operation names."""

    name: str
    prefix: str  # identifier prefix before the hyphen: "dash" gives "dash-<12 hex>"
    subdir: str  # storage subdirectory of the deployment state volume
    record: type[BaseModel]
    conflict: type[RuntimeError]
    noun: str  # noun in conflict messages
    missing_label: str  # label in the missing-record message
    queued_label: str  # current_label of a fresh record
    claim_op: str  # Modal operation name of claim
    fail_op: str  # Modal operation name of fail_dispatch


DEPLOY_KINDS: tuple[DeployKind, ...] = (
    DeployKind(
        name="dashboard",
        prefix="dash",
        subdir="dashboard-deploys",
        record=DashboardDeployRecord,
        conflict=DashboardDeployConflictError,
        noun="Dashboard deployment",
        missing_label="Dashboard deploy",
        queued_label="Queued production deploy (App Base Domain)",
        claim_op="claim_deployment",
        fail_op="fail_dispatch",
    ),
    DeployKind(
        name="docs",
        prefix="docs",
        subdir="docs-deploys",
        record=DocsDeployRecord,
        conflict=DocsDeployConflictError,
        noun="Documentation deployment",
        missing_label="Documentation deploy",
        queued_label="Queued documentation deploy (Cloudflare Pages)",
        claim_op="claim_docs_deployment",
        fail_op="fail_docs_dispatch",
    ),
    DeployKind(
        name="resources",
        prefix="res",
        subdir="resources-deploys",
        record=ResourcesDeployRecord,
        conflict=ResourcesDeployConflictError,
        noun="Resources Dashboard deployment",
        missing_label="Resources Dashboard deploy",
        queued_label="Queued Resources Dashboard deployment",
        claim_op="claim_resources_deployment",
        fail_op="fail_resources_dispatch",
    ),
)


def operation_name(kind: DeployKind, verb: str) -> str:
    """Modal operation name a verb of a kind is served under."""
    names = {
        "create": f"create_{kind.name}_deploy",
        "get": f"get_{kind.name}_deploy",
        "latest": f"get_latest_{kind.name}_deploy",
        "update": f"update_{kind.name}_deploy",
        "claim": kind.claim_op,
        "fail_dispatch": kind.fail_op,
    }
    return names[verb]


def _validate(kinds: tuple[DeployKind, ...]) -> None:
    """Fails at import when the table is inconsistent (ADR 0148 decision 3)."""
    for field in ("name", "prefix", "subdir"):
        values = [getattr(kind, field) for kind in kinds]
        if len(set(values)) != len(values):
            raise ValueError(f"Deploy kinds must have unique {field}: {values}")
    operations = [operation_name(kind, verb) for kind in kinds for verb in VERBS]
    if len(set(operations)) != len(operations):
        raise ValueError(f"Deploy kind operation names collide: {operations}")


_validate(DEPLOY_KINDS)
KINDS_BY_NAME: dict[str, DeployKind] = {kind.name: kind for kind in DEPLOY_KINDS}
# Modal operation name -> (kind name, verb). The deployed state function dispatches on these names.
RPC_OPERATIONS: dict[str, tuple[str, str]] = {
    operation_name(kind, verb): (kind.name, verb) for kind in DEPLOY_KINDS for verb in VERBS
}


def kind(name: str) -> DeployKind:
    try:
        return KINDS_BY_NAME[name]
    except KeyError as exc:
        raise ValueError(f"Unknown deploy kind: {name}") from exc


class DeployJobs:
    """The six verbs of one kind over the JSON volume store (``DeploymentState``)."""

    def __init__(self, store: Any, deploy_kind: DeployKind) -> None:
        self._store = store
        self.kind = deploy_kind

    def create(self, **fields: Any) -> BaseModel:
        """Persists a new queued record unless a cross-kind admission rule or an active job blocks it."""
        self._store._admit_new_job(self.kind.name)
        return create_deploy_job(
            self._store,
            subdir=self.kind.subdir,
            model_cls=self.kind.record,
            conflict_exc_cls=self.kind.conflict,
            conflict_noun=self.kind.noun,
            build_record=lambda: self.kind.record(
                deploy_id=f"{self.kind.prefix}-{uuid.uuid4().hex[:12]}",
                current_label=self.kind.queued_label,
                **fields,
            ),
        )

    def get(self, deploy_id: str, *, reload: bool = True) -> BaseModel | None:
        return get_deploy_job(
            self._store,
            subdir=self.kind.subdir,
            model_cls=self.kind.record,
            deploy_id=deploy_id,
            reload=reload,
        )

    def latest(self, *, reload: bool = True) -> BaseModel | None:
        return get_latest_deploy_job(
            self._store,
            subdir=self.kind.subdir,
            model_cls=self.kind.record,
            reload=reload,
        )

    def update(self, deploy_id: str, *, append_logs: list[str] | None = None, **updates: Any) -> BaseModel:
        return update_deploy_job(
            self._store,
            subdir=self.kind.subdir,
            model_cls=self.kind.record,
            deploy_id=deploy_id,
            missing_label=self.kind.missing_label,
            append_logs=append_logs,
            **updates,
        )

    def claim(self, deploy_id: str, owner: str) -> bool:
        """Grants the one execution claim of a queued record. A second claim returns False."""
        record = self.get(deploy_id)
        state = self._store._admission()
        if record is None or record.status != "queued" or deploy_id in state.claims:
            return False
        state.claims[deploy_id] = owner
        self._store._save_admission(state)
        return True

    def fail_dispatch(self, deploy_id: str) -> BaseModel | None:
        """Fails a queued record nobody claimed, because its worker could not be started."""
        record = self.get(deploy_id)
        if deploy_id in self._store._admission().claims or record is None or record.status != "queued":
            return record
        return self.update(deploy_id, status="failed", error=DISPATCH_FAILURE)
