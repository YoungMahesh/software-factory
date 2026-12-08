"""Durable, revision-scoped queue for host-side runtime image checks."""
from __future__ import annotations

from sandbox.automations import AutomationStore
from sandbox.factory_db import FactoryDatabase

_QUEUED_DETAIL = "Runtime check queued on Factory Host"


class RuntimeCheckQueue:
    """The check queue table; task readiness stays owned by AutomationStore."""

    def __init__(self, database: FactoryDatabase | str, *, automations: AutomationStore | None = None):
        if automations is not None:
            self.automations = automations
            self.database = automations.database
        else:
            self.database = FactoryDatabase.coerce(database)
            self.automations = AutomationStore(self.database)
        self.db_path = self.database.path
        self.database.register_schema("automation_runtime_checks", """CREATE TABLE IF NOT EXISTS automation_runtime_checks (
            task_id TEXT NOT NULL, revision INTEGER NOT NULL, state TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(task_id, revision))""")

    def enqueue(self, task) -> dict:
        with self.database.transaction() as db:
            self.automations.invalidate_for_runtime_check(task)
            db.execute("INSERT OR IGNORE INTO automation_runtime_checks(task_id,revision,state) VALUES(?,?,?)",
                       (task.id, task.revision, "queued"))
            db.execute("UPDATE automation_runtime_checks SET state='queued' WHERE task_id=? AND revision=? AND state IN ('failed','done')",
                       (task.id, task.revision))
        readiness = {"ready": False, "detail": _QUEUED_DETAIL, "checks": []}
        return {"queued": True, "readiness": readiness, "image_digest": None}

    def claim(self) -> tuple[str, int] | None:
        with self.database.transaction() as db:
            row = db.execute("SELECT task_id,revision FROM automation_runtime_checks WHERE state='queued' ORDER BY created_at LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE automation_runtime_checks SET state='running' WHERE task_id=? AND revision=?", (row[0], row[1]))
            return (row[0], row[1]) if row else None

    def finish(self, task_id: str, revision: int, *, failed: bool = False) -> None:
        state = "failed" if failed else "done"
        with self.database.transaction() as db:
            db.execute("UPDATE automation_runtime_checks SET state=? WHERE task_id=? AND revision=?", (state, task_id, revision))

    def recover_claims(self) -> None:
        with self.database.transaction() as db:
            db.execute("UPDATE automation_runtime_checks SET state='queued' WHERE state='running'")
