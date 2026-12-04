"""Tests for the marker gated conflict-free usage layout."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
import unittest

from shared.t3_usage_sync import T3UsageSync


class TestT3UsageLayout(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.storage = self.root / "storage"
        self.cache = self.storage / "cache"
        self.cache.mkdir(parents=True)
        self.base = self.cache / "usage-scan-cache-v17.json"
        self.base.write_text(json.dumps({"version": 17, "files": {}, "sources": [], "models": [], "sessions": [], "coveredSince": 1}))
        (self.storage / ".usage-layout").write_text("records-1\n")
        self.base_bytes = self.base.read_bytes()

    def tearDown(self):
        self.temp.cleanup()

    def syncer(self, label, storage=None):
        return T3UsageSync(storage or self.storage, self.root / label / "userdata", home_dir=self.root / label / "home")

    def test_two_sandboxes_merge_independent_cache_and_opencode_files(self):
        snapshots = [self.root / "snapshot-one", self.root / "snapshot-two"]
        for snapshot in snapshots:
            shutil.copytree(self.storage, snapshot)
        sandboxes = [self.syncer("one", snapshots[0]), self.syncer("two", snapshots[1])]
        for syncer, key in zip(sandboxes, ("first", "second")):
            syncer.hydrate()
            cache = syncer.userdata_dir / "usage-scan-cache-v17.json"
            data = json.loads(cache.read_text())
            data["files"][key] = {"tokens": key}
            cache.write_text(json.dumps(data))
            opencode = syncer.home_dir / ".local/share/opencode/opencode.db"
            opencode.parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(opencode) as db:
                db.execute("create table item (value text)")
                db.execute("insert into item values (?)", (key,))
            with unittest.mock.patch.dict(os.environ, {"SANDBOX_NAME": key}):
                syncer.sync()
        # Modal v1 commits each sandbox's changed paths to shared storage.
        for snapshot in snapshots:
            for folder in ("cache/deltas", "opencode"):
                for path in (snapshot / folder).glob("*"):
                    destination = self.storage / folder / path.name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, destination)
        self.assertEqual(self.base.read_bytes(), self.base_bytes)
        deltas = list((self.cache / "deltas").glob("*.json"))
        self.assertEqual({p.name for p in deltas}, {"first.json", "second.json"})
        self.assertFalse(any(p.name == "usage-scan-cache-v17.json" for p in deltas))
        third = self.syncer("third")
        third.hydrate()
        merged = json.loads((third.userdata_dir / self.base.name).read_text())
        self.assertEqual(set(merged["files"]), {"first", "second"})
        persisted = list((self.storage / "opencode").glob("opencode-*.db"))
        self.assertEqual({p.name for p in persisted}, {"opencode-first.db", "opencode-second.db"})

    def test_name_sanitization_adds_hash_only_when_needed(self):
        from shared.t3_usage_layout import sandbox_name
        self.assertEqual(sandbox_name({"SANDBOX_NAME": "clean-123", "APP_NAME": "fallback"}), "clean-123")
        reduced = sandbox_name({"SANDBOX_NAME": "bad/name", "APP_NAME": "fallback"})
        self.assertRegex(reduced, r"^badname-[a-f0-9]{8}$")

    def test_hydrate_merges_local_cache_and_later_name_wins_equal_mtime_tie(self):
        delta_dir = self.cache / "deltas"
        delta_dir.mkdir()
        payloads = {
            "a.json": {"version": 17, "files": {"shared": "a"}},
            "z.json": {"version": 17, "files": {"shared": "z"}},
        }
        tie = time.time_ns()
        for name, payload in payloads.items():
            path = delta_dir / name
            path.write_text(json.dumps(payload))
            os.utime(path, ns=(tie, tie))
        syncer = self.syncer("local")
        syncer.userdata_dir.mkdir(parents=True)
        (syncer.userdata_dir / self.base.name).write_text(json.dumps({"version": 17, "files": {"local": 1}}))
        syncer.hydrate()
        merged = json.loads((syncer.userdata_dir / self.base.name).read_text())
        self.assertEqual(merged["files"], {"local": 1, "shared": "z"})

    def test_same_name_relaunch_retains_prior_entries_and_version_mismatch_is_ignored(self):
        syncer = self.syncer("same")
        with unittest.mock.patch.dict(os.environ, {"SANDBOX_NAME": "same"}):
            syncer.hydrate()
            local = syncer.userdata_dir / self.base.name
            data = json.loads(local.read_text())
            data["files"]["kept"] = {"tokens": 3}
            local.write_text(json.dumps(data))
            syncer.sync()
            (self.cache / "deltas" / "foreign.json").write_text(json.dumps({"version": 16, "files": {"old": {}}}))
            relaunched = self.syncer("relaunch")
            relaunched.hydrate()
            self.assertIn("kept", json.loads((relaunched.userdata_dir / self.base.name).read_text())["files"])
            (relaunched.userdata_dir / self.base.name).write_text(json.dumps({"version": 18, "files": {"kept": {"tokens": 4}}}))
            relaunched.sync()
        delta = json.loads((self.cache / "deltas/same.json").read_text())
        self.assertEqual(delta["version"], 18)
        self.assertEqual(set(delta["files"]), {"kept"})

    def test_compact_preserves_merged_content_and_marker_absence_uses_legacy(self):
        syncer = self.syncer("one")
        syncer.hydrate()
        delta_dir = self.cache / "deltas"
        delta_dir.mkdir()
        (delta_dir / "one.json").write_text(json.dumps({"version": 17, "files": {"x": 1}}))
        with unittest.mock.patch.dict(os.environ, {"SANDBOX_NAME": "one"}):
            syncer.sync()
        # A fresh launch sees the same union before and after compaction.
        fresh = self.syncer("fresh")
        fresh.hydrate()
        content_before = json.loads((fresh.userdata_dir / self.base.name).read_text())
        from shared.t3_usage_layout import compact
        compact(self.cache)
        after = self.syncer("after")
        after.hydrate()
        self.assertEqual(json.loads((after.userdata_dir / self.base.name).read_text()), content_before)
        (self.storage / ".usage-layout").unlink()
        legacy = self.syncer("legacy")
        legacy.hydrate()
        legacy.sync()
        self.assertEqual(list((self.cache / "deltas").glob("*.json")), [])
        self.assertFalse(list((self.storage / "opencode").glob("opencode-*.db")))


if __name__ == "__main__":
    unittest.main()
