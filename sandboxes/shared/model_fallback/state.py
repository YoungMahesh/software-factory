"""Durable per-sandbox enrollment and recovery journal."""
import json
from pathlib import Path
import sqlite3
from contextlib import contextmanager


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS enrollments (owner TEXT, thread TEXT, data TEXT, PRIMARY KEY(owner, thread))")
        self.path.chmod(0o600)

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, timeout=15)
        try:
            with conn:
                conn.execute("PRAGMA journal_mode=WAL")
                yield conn
        finally:
            conn.close()

    def list(self, owner):
        with self.connection() as conn:
            return [json.loads(row[0]) for row in conn.execute("SELECT data FROM enrollments WHERE owner=?", (owner,))]

    def get(self, owner, thread):
        with self.connection() as conn:
            row = conn.execute("SELECT data FROM enrollments WHERE owner=? AND thread=?", (owner, thread)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, owner, state, expected_generation=None):
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if expected_generation:
                row = conn.execute("SELECT data FROM enrollments WHERE owner=? AND thread=?", (owner, state["thread_id"])).fetchone()
                if not row or json.loads(row[0])["generation"] != expected_generation:
                    return False
            conn.execute("INSERT OR REPLACE INTO enrollments VALUES (?,?,?)", (owner, state["thread_id"], json.dumps(state)))
        return True
