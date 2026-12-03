"""One serialized writer for deployment jobs, execution claims, and maintenance admission."""


from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from sandbox._deploy_state import ACTIVE_DEPLOY_STATUSES, is_stale_active_deploy, list_deploy_jobs_unlocked
from sandbox._json_volume_store import JsonVolumeStore
from sandbox.dashboard_self_deploy import DashboardDeployConflictError
from sandbox.docs_deploy import DocsDeployConflictError
from sandbox.resources_deploy import ResourcesDeployConflictError
from sandbox.deployments._kinds import DEPLOY_KINDS, DeployJobs, DeployKind, RPC_OPERATIONS, kind, operation_name


class AdmissionState(BaseModel):
    owner: str | None = None
    active: dict[str, str] = Field(default_factory=dict)
    claims: dict[str, str] = Field(default_factory=dict)


class DeploymentState(JsonVolumeStore):
    """Only Deployment Backend's state function mounts this store's dedicated Volume."""

    def __init__(self, root_dir: Path | str | None = None, volume: Any | None = None) -> None:
        super().__init__(
            root_dir=root_dir,
            volume=volume,
            default_mount_path="/root/.deployment-state",
            default_local_dir=Path.home() / ".modal" / "deployment-state",
            default_volume_name="factory-deployment-state-v1",
        )

    def jobs(self, name: str) -> DeployJobs:
        """The create, get, latest, update, claim and fail_dispatch verbs of one deploy kind."""
        return DeployJobs(self, kind(name))

    def _admission(self):
        return self._read_model_file(self.root_dir / "admission.json", AdmissionState) or AdmissionState()

    def _save_admission(self, state):
        self._write_model_file(self.root_dir / "admission.json", state)
        self._commit_volume()

    def admit(self, token: str, label: str, *, parent=None):
        state = self._admission()
        if token in state.active:
            return
        if state.owner and parent not in state.active:
            raise RuntimeError("Factory Backend maintenance is in progress.")
        state.active[token] = label
        self._save_admission(state)

    def start_activity(self, token, label):
        # A retried input may arrive after its original attempt released admission.
        # Re-admit it only while the gate is open; never run an untracked retry.
        self.admit(token, label)

    def release(self, token):
        state = self._admission()
        state.active.pop(token, None)
        self._save_admission(state)

    def close_admission(self, owner):
        state = self._admission()
        if state.owner not in (None, owner):
            raise RuntimeError(f"Maintenance is owned by deployment {state.owner}.")
        state.owner = owner
        self._save_admission(state)
        return state.active

    def open_admission(self, owner):
        state = self._admission()
        if state.owner != owner:
            raise RuntimeError("Cannot release another deployment's maintenance window.")
        state.owner = None
        self._save_admission(state)

    def admission_status(self):
        return self._admission().model_dump()

    def _admit_new_job(self, kind_name: str) -> None:
        """Cross-kind rules that gate a new job. They stay imperative (ADR 0151 decision 3)."""
        owner = self._admission().owner
        upgrading = owner == "deployment-backend-upgrade"
        if kind_name == "dashboard":
            if owner:
                raise DashboardDeployConflictError(
                    f"Maintenance remains owned by deployment {owner}; recover it first."
                )
            for rec in self._records("dashboard"):
                if rec.status not in ("ready", "failed", "partial"):
                    raise DashboardDeployConflictError(
                        f"Deployment '{rec.deploy_id}' is still {rec.status}; no automatic stale takeover."
                    )
            for rec in self._records("resources"):
                if rec.status in ACTIVE_DEPLOY_STATUSES and not is_stale_active_deploy(rec):
                    raise DashboardDeployConflictError(
                        f"Resources Dashboard deployment '{rec.deploy_id}' is still {rec.status}; "
                        "wait for it to finish before deploying Factory Dashboard."
                    )
        elif kind_name == "docs":
            if upgrading:
                raise DocsDeployConflictError("Deployment Backend is being upgraded.")
        elif kind_name == "resources":
            if upgrading:
                raise ResourcesDeployConflictError("Deployment Backend is being upgraded.")
            for rec in self._records("dashboard"):
                if rec.status not in ("ready", "failed", "partial"):
                    raise ResourcesDeployConflictError(
                        f"Factory Dashboard deployment '{rec.deploy_id}' is still {rec.status}; "
                        "wait for it to finish before deploying Resources Dashboard."
                    )

    def _records(self, kind_name: str) -> list[BaseModel]:
        declared: DeployKind = kind(kind_name)
        return list_deploy_jobs_unlocked(self, declared.subdir, declared.record)

    def begin_upgrade(self):
        for declared in DEPLOY_KINDS:
            for record in self._records(declared.name):
                if record.status not in ("ready", "failed", "partial") and not (
                    declared.name != "dashboard" and is_stale_active_deploy(record)
                ):
                    raise RuntimeError(f"Wait for deployment {record.deploy_id} before upgrading Deployment Backend.")
        return self.close_admission("deployment-backend-upgrade")

    def retry_dashboard(self, deploy_id):
        jobs = self.jobs("dashboard")
        previous = jobs.get(deploy_id)
        latest = jobs.latest()
        if previous is None or previous.status != "partial" or not previous.backend_verified:
            raise ValueError("Only a partial deployment with a verified backend supports dashboard-only retry.")
        if latest.deploy_id != previous.deploy_id:
            raise ValueError("A newer deployment superseded this retry.")
        created = jobs.create(control_plane_url=previous.control_plane_url)
        return jobs.update(created.deploy_id, commit=previous.commit,
            commit_short=previous.commit_short, backend_verified=True, dashboard_only=True,
            config_secret=previous.config_secret, retry_of=previous.deploy_id)

    # The deployment pipeline (deployments/_pipeline.py) still calls these dashboard names. They delegate to
    # jobs("dashboard") and are kept only until that module moves to jobs(); nothing else uses them.
    def claim_deployment(self, deploy_id, owner):
        return self.jobs("dashboard").claim(deploy_id, owner)

    def get_dashboard_deploy(self, deploy_id, **kwargs):
        return self.jobs("dashboard").get(deploy_id, **kwargs)

    def update_dashboard_deploy(self, deploy_id, **fields):
        return self.jobs("dashboard").update(deploy_id, **fields)


# Admission operations keep their names on the wire. Deploy job operations come from RPC_OPERATIONS.
_ADMISSION_OPERATIONS = frozenset({
    "admit", "start_activity", "release", "close_admission", "open_admission", "admission_status",
    "retry_dashboard", "begin_upgrade",
})


def dispatch(store: DeploymentState, operation: str, args: tuple, kwargs: dict):
    if operation in _ADMISSION_OPERATIONS:
        call = getattr(store, operation)
    elif operation in RPC_OPERATIONS:
        kind_name, verb = RPC_OPERATIONS[operation]
        call = getattr(store.jobs(kind_name), verb)
    else:
        raise ValueError(f"Unsupported deployment operation: {operation}")
    with store._lock:
        store._reload_volume()
        return call(*args, **kwargs)


class _RemoteJobs:
    """The same six verbs of one kind, sent to the deployed state function."""

    def __init__(self, send, deploy_kind: DeployKind):
        self._send = send
        self._kind = deploy_kind

    def _call(self, verb, args, kwargs):
        return self._send(operation_name(self._kind, verb), args, kwargs)

    def create(self, **fields):
        return self._call("create", (), fields)

    def get(self, deploy_id, **kwargs):
        return self._call("get", (deploy_id,), kwargs)

    def latest(self, **kwargs):
        return self._call("latest", (), kwargs)

    def update(self, deploy_id, **fields):
        return self._call("update", (deploy_id,), fields)

    def claim(self, deploy_id, owner):
        return self._call("claim", (deploy_id, owner), {})

    def fail_dispatch(self, deploy_id):
        return self._call("fail_dispatch", (deploy_id,), {})


class DeploymentClient:
    def __init__(self, send):
        self._send = send

    def jobs(self, name: str) -> _RemoteJobs:
        return _RemoteJobs(self._send, kind(name))

    def __getattr__(self, name):
        if name not in _ADMISSION_OPERATIONS and name not in RPC_OPERATIONS:
            raise AttributeError(name)
        return lambda *args, **kwargs: self._send(name, args, kwargs)
