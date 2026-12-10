"""Durable Test Run records in the shared FactoryDatabase."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
import json
import re
import secrets
import time

from sandbox.factory_db import FactoryDatabase

TERMINAL = {"passed", "failed", "error", "cancelled", "timed_out", "interrupted"}
ACTIVE = {"queued", "running"}
RUN_ID_PATTERN = re.compile(r"^trun_[A-Fa-f0-9]{24}$")


def now():
    return datetime.now(timezone.utc).isoformat()


class TestRunStore:
    __test__ = False
    def __init__(self, database, *, clock=None):
        self.database = FactoryDatabase.coerce(database)
        self.clock = clock or time.time
        self.database.register_schema("testing", """
            CREATE TABLE IF NOT EXISTS test_runs(
              id TEXT PRIMARY KEY, component TEXT NOT NULL, suite TEXT NOT NULL,
              status TEXT NOT NULL, active_slot INTEGER, client_request_id TEXT UNIQUE,
              cancel_requested INTEGER NOT NULL DEFAULT 0, worker_id TEXT,
              lease_expires_at REAL, stage TEXT, stage_message TEXT,
              stages TEXT NOT NULL DEFAULT '[]', report TEXT, artifacts TEXT NOT NULL DEFAULT '[]', selection TEXT,
              error TEXT, created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
              updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1);
            CREATE UNIQUE INDEX IF NOT EXISTS test_runs_active_slot ON test_runs(active_slot) WHERE active_slot IS NOT NULL;
            CREATE INDEX IF NOT EXISTS test_runs_created ON test_runs(created_at DESC);
            CREATE TABLE IF NOT EXISTS test_worker_presence(worker_id TEXT PRIMARY KEY,
              runner_image TEXT, last_seen_at TEXT NOT NULL);
        """)

    @staticmethod
    def _view(row):
        if not row: return None
        result = dict(row)
        for key in ("stages", "report", "artifacts", "selection"):
            result[key] = json.loads(result[key]) if result[key] else None
        return result

    def _reconcile(self, conn):
        stamp = now()
        conn.execute("UPDATE test_runs SET status='interrupted', active_slot=NULL, error=COALESCE(error,'Worker lease expired'), finished_at=?, updated_at=?, revision=revision+1 WHERE status='running' AND lease_expires_at < ?", (stamp, stamp, self.clock()))

    def create(self, component, suite, request_id, selection=None):
        with self.database.transaction() as conn:
            self._reconcile(conn)
            existing = conn.execute("SELECT * FROM test_runs WHERE client_request_id=?", (request_id,)).fetchone()
            if existing: return self._view(existing), "existing"
            active = conn.execute("SELECT * FROM test_runs WHERE active_slot=1 LIMIT 1").fetchone()
            if active: return {"conflict": self._view(active)}, "conflict"
            run_id = "trun_" + secrets.token_hex(12)
            stamp = now()
            conn.execute("INSERT INTO test_runs(id,component,suite,status,active_slot,client_request_id,selection,created_at,updated_at) VALUES(?,?,?,'queued',1,?,?,?,?)", (run_id, component, suite, request_id, json.dumps(selection) if selection else None, stamp, stamp))
            return self._view(conn.execute("SELECT * FROM test_runs WHERE id=?", (run_id,)).fetchone()), "created"

    def get(self, run_id):
        with self.database.transaction() as conn:
            self._reconcile(conn)
            return self._view(conn.execute("SELECT * FROM test_runs WHERE id=?", (run_id,)).fetchone())

    def get_by_request_id(self, request_id):
        with self.database.transaction() as conn:
            self._reconcile(conn)
            return self._view(conn.execute("SELECT * FROM test_runs WHERE client_request_id=?", (request_id,)).fetchone())

    def list(self, component=None, limit=50):
        with self.database.transaction() as conn:
            self._reconcile(conn)
            sql, args = "SELECT * FROM test_runs", []
            if component: sql += " WHERE component=?"; args.append(component)
            sql += " ORDER BY (active_slot=1) DESC, created_at DESC LIMIT ?"; args.append(limit)
            return [self._view(row) for row in conn.execute(sql, args)]

    def claim(self, worker_id, lease_seconds, runner_image=None):
        with self.database.transaction() as conn:
            self._reconcile(conn)
            stamp = now()
            conn.execute("INSERT INTO test_worker_presence(worker_id,runner_image,last_seen_at) VALUES(?,?,?) ON CONFLICT(worker_id) DO UPDATE SET runner_image=excluded.runner_image,last_seen_at=excluded.last_seen_at", (worker_id, runner_image, stamp))
            row = conn.execute("SELECT id FROM test_runs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row: return None
            expires = self.clock() + lease_seconds
            conn.execute("UPDATE test_runs SET status='running',worker_id=?,lease_expires_at=?,started_at=?,updated_at=?,revision=revision+1 WHERE id=? AND status='queued'", (worker_id, expires, stamp, stamp, row[0]))
            return self._view(conn.execute("SELECT * FROM test_runs WHERE id=?", (row[0],)).fetchone())

    def heartbeat(self, run_id, worker_id, body, lease_seconds=60):
        with self.database.transaction() as conn:
            self._reconcile(conn)
            row = conn.execute("SELECT * FROM test_runs WHERE id=?", (run_id,)).fetchone()
            if not row or row["status"] != "running" or row["worker_id"] != worker_id: return None
            stamp = now()
            conn.execute("UPDATE test_runs SET stage=?,stage_message=?,stages=?,lease_expires_at=?,updated_at=?,revision=revision+1 WHERE id=?", (body.get("stage"), body.get("stage_message"), json.dumps(body.get("stages", [])), self.clock()+lease_seconds, stamp, run_id))
            return {"cancel_requested": bool(row["cancel_requested"])}

    def cancel(self, run_id):
        with self.database.transaction() as conn:
            row=conn.execute("SELECT * FROM test_runs WHERE id=?",(run_id,)).fetchone()
            if not row:return None
            if row["status"]=="queued": conn.execute("UPDATE test_runs SET status='cancelled',active_slot=NULL,finished_at=?,updated_at=?,revision=revision+1 WHERE id=?",(now(),now(),run_id))
            elif row["status"]=="running": conn.execute("UPDATE test_runs SET cancel_requested=1,updated_at=?,revision=revision+1 WHERE id=?",(now(),run_id))
            return self._view(conn.execute("SELECT * FROM test_runs WHERE id=?",(run_id,)).fetchone())

    def finish(self, run_id, worker_id, body, required_stages=(), required_artifacts=()):
        if body.get("outcome") not in TERMINAL:
            raise ValueError("Outcome must be a terminal status")
        with self.database.transaction() as conn:
            row=conn.execute("SELECT * FROM test_runs WHERE id=?",(run_id,)).fetchone()
            if not row or row["status"]!="running" or row["worker_id"]!=worker_id:return None
            outcome=body["outcome"]
            stages=(body.get("report") or {}).get("stages",json.loads(row["stages"]))
            passed={s.get("id") for s in stages if s.get("status")=="passed"}
            artifacts=body.get("artifacts",[])
            if outcome=="passed" and (not set(required_stages)<=passed or not set(required_artifacts)<=set(artifacts)): raise ValueError("Passed runs require all required stages and artifacts")
            stamp=now()
            conn.execute("UPDATE test_runs SET status=?,active_slot=NULL,report=?,artifacts=?,error=?,finished_at=?,updated_at=?,revision=revision+1 WHERE id=?",(outcome,json.dumps(body.get("report")),json.dumps(artifacts),body.get("error"),stamp,stamp,run_id))
            return self._view(conn.execute("SELECT * FROM test_runs WHERE id=?",(run_id,)).fetchone())

    def delete(self, run_id):
        if not RUN_ID_PATTERN.fullmatch(run_id): return None
        with self.database.transaction() as conn:
            row=conn.execute("SELECT * FROM test_runs WHERE id=?",(run_id,)).fetchone()
            if not row:return None
            if row["status"] not in TERMINAL: raise RuntimeError("Run is active")
            conn.execute("DELETE FROM test_runs WHERE id=?",(run_id,))
            return self._view(row)
