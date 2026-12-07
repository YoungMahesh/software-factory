"""Tests for the Factory Host's T3 Code Server Pairing URL endpoints."""

import base64
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from sandbox.web import app


_SCHEMA = """
CREATE TABLE auth_pairing_links (
  id TEXT PRIMARY KEY,
  credential TEXT NOT NULL UNIQUE,
  method TEXT NOT NULL,
  scopes TEXT NOT NULL,
  subject TEXT NOT NULL,
  label TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  consumed_at TEXT,
  revoked_at TEXT
)
"""


class TestFactoryHostT3PairingAPI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name)
        self.env_patcher = patch.dict(
            os.environ,
            {
                "WEB_UI_USERNAME": "testadmin",
                "WEB_UI_PASSWORD": "testpassword",
                "T3_HOST_BASE_DIR": str(self.base_dir),
                "T3_HOST_PUBLIC_URL": "https://t3.factory.example",
            },
        )
        self.env_patcher.start()
        auth_bytes = base64.b64encode(b"testadmin:testpassword").decode("utf-8")
        self.client = TestClient(app, headers={"Authorization": f"Basic {auth_bytes}"})

    def tearDown(self):
        self.env_patcher.stop()
        self.temp_dir.cleanup()

    def _create_database(self, rows):
        userdata = self.base_dir / "userdata"
        userdata.mkdir(parents=True)
        connection = sqlite3.connect(userdata / "statev2.sqlite")
        connection.execute(_SCHEMA)
        connection.executemany(
            "INSERT INTO auth_pairing_links "
            "(id, credential, method, scopes, subject, label, created_at, expires_at, consumed_at, revoked_at) "
            "VALUES (?, ?, 'script', '[]', 'host', ?, ?, ?, ?, ?)",
            rows,
        )
        connection.commit()
        connection.close()

    def test_list_reports_unavailable_before_the_host_server_starts(self):
        res = self.client.get("/api/host/t3-links")

        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertFalse(data["available"])
        self.assertEqual(data["t3_url"], "https://t3.factory.example")
        self.assertEqual(data["links"], [])
        self.assertIn("not deployed", data["reason"])

    def test_list_returns_host_links_and_statuses_without_a_sandbox(self):
        self._create_database(
            [
                (
                    "id-used",
                    "USED_TOK",
                    "Host",
                    "2026-12-01T09:00:00Z",
                    "2099-01-01T00:00:00Z",
                    "2026-12-01T09:01:00Z",
                    None,
                ),
                (
                    "id-expired",
                    "EXPIRED_TOK",
                    "Host",
                    "2026-12-01T09:02:00Z",
                    "2020-01-01T00:00:00Z",
                    None,
                    None,
                ),
                (
                    "id-active",
                    "ACTIVE_TOK",
                    "Host",
                    "2026-12-01T09:03:00Z",
                    "2099-01-01T00:00:00Z",
                    None,
                    None,
                ),
            ]
        )

        res = self.client.get("/api/host/t3-links")

        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["available"])
        self.assertEqual(
            [(item["id"], item["status"]) for item in data["links"]],
            [("id-used", "used"), ("id-expired", "expired"), ("id-active", "active")],
        )
        self.assertEqual(
            data["links"][2]["url"],
            "https://t3.factory.example/pair#token=ACTIVE_TOK",
        )

    @patch("sandbox.t3_pairing._host.subprocess.run")
    def test_generate_mints_a_single_use_link_for_the_host(self, mock_run):
        self._create_database([])
        mock_run.return_value.returncode = 0
        mock_run.return_value.stdout = json.dumps(
            {
                "id": "id-new",
                "credential": "NEW_TOK",
                "label": "Factory Host Pairing",
                "expiresAt": "2099-01-01T00:00:00Z",
            }
        )
        mock_run.return_value.stderr = ""

        res = self.client.post("/api/host/t3-links")

        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["id"], "id-new")
        self.assertEqual(data["url"], "https://t3.factory.example/pair#token=NEW_TOK")
        self.assertEqual(data["status"], "active")
        command = mock_run.call_args.args[0]
        self.assertEqual(
            command[:3], [mock_run.call_args.args[0][0], "auth", "pairing"]
        )
        self.assertIn("--base-dir", command)
        self.assertIn(str(self.base_dir), command)
        self.assertIn("--base-url", command)
        self.assertIn("https://t3.factory.example", command)
        self.assertEqual(command[-1], "--json")

    def test_generate_is_unavailable_before_the_host_server_is_deployed(self):
        res = self.client.post("/api/host/t3-links")

        self.assertEqual(res.status_code, 409)
        self.assertIn("not deployed", res.json()["detail"])
