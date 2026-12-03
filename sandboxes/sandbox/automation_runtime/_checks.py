"""Durable, revision-scoped queue for host-side runtime image checks."""
from __future__ import annotations

import sqlite3
import json
import threading
from pathlib import Path


class RuntimeCheckQueue:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS automation_runtime_checks (
                task_id TEXT NOT NULL, revision INTEGER NOT NULL, state TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(task_id, revision))""")

    def _connect(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.db_path, timeout=15, isolation_level=None)
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def enqueue(self, task) -> dict:
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT revision,data FROM automation_tasks WHERE id=?", (task.id,)).fetchone()
            if row is None or row[0] != task.revision:
                db.rollback()
                from sandbox.automations import AutomationConflict
                raise AutomationConflict("Task revision changed before runtime check")
            current = json.loads(row[1])
            current.update(enabled=False, image_digest=None, readiness={
                "ready": False, "detail": "Runtime check queued on Factory Host", "checks": []})
            db.execute("UPDATE automation_tasks SET data=? WHERE id=? AND revision=?",
                       (json.dumps(current), task.id, task.revision))
            db.execute("INSERT OR IGNORE INTO automation_runtime_checks(task_id,revision,state) VALUES(?,?,?)",
                       (task.id, task.revision, "queued"))
            db.execute("UPDATE automation_runtime_checks SET state='queued' WHERE task_id=? AND revision=? AND state IN ('failed','done')",
                       (task.id, task.revision))
            db.commit()
        return {"queued": True, "readiness": {"ready": False, "detail": "Runtime check queued on Factory Host", "checks": []},
                "image_digest": None}

    def claim(self) -> tuple[str, int] | None:
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT task_id,revision FROM automation_runtime_checks WHERE state='queued' ORDER BY created_at LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE automation_runtime_checks SET state='running' WHERE task_id=? AND revision=?", row)
            db.commit()
            return (row[0], row[1]) if row else None

    def finish(self, task_id: str, revision: int, *, failed: bool = False) -> None:
        state = "failed" if failed else "done"
        with self._lock, self._connect() as db:
            db.execute("UPDATE automation_runtime_checks SET state=? WHERE task_id=? AND revision=?", (state, task_id, revision))

    def recover_claims(self) -> None:
        with self._lock, self._connect() as db:
            db.execute("UPDATE automation_runtime_checks SET state='queued' WHERE state='running'")
