"""Unit tests for the T3 Code usage synchronizer (ADR 0156): the layout-marker guard and the records-1 behaviour."""

import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from shared.t3_usage_sync import T3UsageSync, main

CACHE = "usage-scan-cache-v17.json"
ENTRY = {"s": 1, "m": 1, "p": "claude", "r": [[1, 0, 0, 1, 0, 0, 1, 0, "d", 0.1, 0]], "t": [], "mr": 0, "o": 1,
         "gl": 0, "gh": 0, "cs": None}
DOC = {"version": 17, "files": {"/root/.claude/projects/a.jsonl": ENTRY}, "sources": {}, "models": ["m"], "sessions": ["s"]}


def _tree(root: Path) -> dict[str, int]:
    return {str(p.relative_to(root)): (p.stat().st_size if p.is_file() else -1) for p in sorted(root.rglob("*"))}


class TestT3UsageSync(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.storage = self.root / "storage"
        self.userdata = self.root / "userdata"
        self.home = self.root / "home"
        env_patch = patch.dict("os.environ", {"SANDBOX_NAME": "sb-test"})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME"):
            os.environ.pop(name, None)

    def tearDown(self):
        self.temp_dir.cleanup()

    def syncer(self) -> T3UsageSync:
        return T3UsageSync(storage_dir=self.storage, userdata_dir=self.userdata, home_dir=self.home)

    def volume(self, *, marked: bool) -> None:
        """A volume holding what an earlier layout left behind, with or without the layout marker."""
        for relative, text in {
            "cache/usage-scan-cache-v17.json": json.dumps(DOC),
            "conversations/old.db": "antigravity",
            "claude/proj/chat.jsonl": "claude transcript",
            "codex/session.jsonl": "codex transcript",
            "opencode/opencode.db": "legacy opencode",
        }.items():
            path = self.storage / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        if marked:
            (self.storage / ".usage-layout").write_text("records-1\n")

    def test_a_missing_volume_is_skipped(self):
        syncer = self.syncer()
        zeros = {"caches": 0, "conversations": 0, "transcripts": 0}
        self.assertEqual(syncer.hydrate(), zeros)
        self.assertEqual(syncer.sync(), zeros)
        self.assertFalse(self.userdata.exists())

    def test_a_volume_without_the_marker_is_never_written_to(self):
        self.volume(marked=False)
        before = _tree(self.storage)
        syncer = self.syncer()
        (self.userdata).mkdir()
        (self.userdata / CACHE).write_text(json.dumps(DOC))
        transcript = self.home / ".claude/projects/p/s.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text("live transcript")
        with self.assertLogs("t3-usage-sync", level="WARNING") as logged:
            for _ in range(3):
                syncer.hydrate()
                syncer.sync()
        self.assertEqual(_tree(self.storage), before)
        self.assertEqual([p.name for p in self.userdata.iterdir()], [CACHE])
        self.assertEqual(sum("layout marker" in line for line in logged.output), 1)  # said once, not every cycle
        self.assertEqual(syncer.status()["layout"], "none")

    def test_a_marker_volume_hydrates_the_usage_cache_and_nothing_else(self):
        self.volume(marked=True)
        before = _tree(self.storage)
        counts = self.syncer().hydrate()
        self.assertEqual(counts, {"caches": 1, "conversations": 0, "transcripts": 0})
        self.assertEqual(sorted(p.name for p in self.userdata.iterdir() if p.name.startswith("usage-scan-cache")), [CACHE])
        self.assertFalse((self.home / ".gemini").exists())
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".codex").exists())
        self.assertEqual(_tree(self.storage), before)

    def test_a_marker_volume_receives_usage_records_and_no_history(self):
        self.volume(marked=True)
        self.userdata.mkdir()
        (self.userdata / CACHE).write_text(json.dumps({**DOC, "files": {"/root/.claude/projects/new.jsonl": ENTRY}}))
        (self.home / ".claude/projects/p").mkdir(parents=True)
        (self.home / ".claude/projects/p/s.jsonl").write_text("live claude")
        (self.home / ".codex/sessions").mkdir(parents=True)
        (self.home / ".codex/sessions/r.jsonl").write_text("live codex")
        live = self.home / ".local/share/opencode/opencode.db"
        live.parent.mkdir(parents=True)
        with sqlite3.connect(live) as db:
            db.execute("create table item (value text)")
        counts = self.syncer().sync()
        self.assertEqual(counts["caches"], 1)
        self.assertEqual(counts["transcripts"], 1)  # the per-sandbox OpenCode database
        self.assertEqual(json.loads((self.storage / "cache/deltas/sb-test.json").read_text())["files"].keys(),
                         {"/root/.claude/projects/new.jsonl"})
        self.assertTrue((self.storage / "opencode/opencode-sb-test.db").is_file())
        for live in ("s.jsonl", "r.jsonl"):  # the sandbox's own transcripts never reach the volume
            self.assertFalse(list(self.storage.rglob(live)))
        self.assertEqual((self.storage / "claude/proj/chat.jsonl").read_text(), "claude transcript")  # left as found

    def test_status_reports_accurate_counts(self):
        syncer = self.syncer()
        initial = syncer.status()
        self.assertFalse(initial["storage_mounted"])
        self.assertEqual((initial["persisted_conversations"], initial["persisted_cache_files"]), (0, 0))
        self.volume(marked=True)
        updated = syncer.status()
        self.assertTrue(updated["storage_mounted"])
        self.assertEqual(updated["layout"], "records-1")
        self.assertEqual((updated["persisted_conversations"], updated["persisted_cache_files"]), (1, 1))

    def test_cli_subcommands_run_on_marked_and_unmarked_volumes(self):
        for marked in (True, False):
            with self.subTest(marked=marked):
                self.volume(marked=marked)
                for action in ("status", "hydrate", "sync", "compact"):
                    code = main([
                        "--storage-dir", str(self.storage), "--userdata-dir", str(self.userdata),
                        "--home-dir", str(self.home), action,
                    ])
                    self.assertEqual(code, 0)
                (self.storage / ".usage-layout").unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
