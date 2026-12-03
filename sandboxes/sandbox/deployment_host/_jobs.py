"""Deploy job verbs of the Deployment Backend's SQLite store, one accessor per kind (ADR 0151)."""

from sandbox.deployments._kinds import DISPATCH_FAILURE, DeployKind


class HostJobs:
    """The six verbs of one kind over the SQLite job table, with the surface of the JSON volume ``DeployJobs``."""

    def __init__(self, store, deploy_kind: DeployKind):
        self._store = store
        self.kind = deploy_kind

    def create(self, **fields):
        record = self._store.enqueue(self.kind.name, config_id=self._store.control_status()["active_config"])
        return self._store.update(self.kind.name, record.deploy_id, **fields) if fields else record

    def get(self, deploy_id, **_):
        return self._store.get(self.kind.name, deploy_id)

    def latest(self, **_):
        return self._store.get_latest(self.kind.name)

    def update(self, deploy_id, **fields):
        return self._store.update(self.kind.name, deploy_id, **fields)

    def claim(self, deploy_id, owner):
        record = self.get(deploy_id)
        if record and record.status == "cloning" and record.claimed_by == owner:
            return True
        return self._store.claim(self.kind.name, deploy_id, owner)

    def fail_dispatch(self, deploy_id):
        record = self.get(deploy_id)
        if record is None or record.status != "queued" or record.claimed_by:
            return record
        return self.update(deploy_id, status="failed", error=DISPATCH_FAILURE)
