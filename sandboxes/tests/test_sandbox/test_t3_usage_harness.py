"""Integration checks for the isolated T3 usage verification harness."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

_HARNESS_PATH = Path(__file__).resolve().parents[2] / "scripts/t3_usage_harness.py"
_SPEC = importlib.util.spec_from_file_location("t3_usage_harness", _HARNESS_PATH)
harness = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(harness)


class TestT3UsageHarness(unittest.TestCase):
    def test_missing_binary_is_reported_without_starting_server(self):
        with patch.object(harness, "T3_BINARY", Path("/missing/t3")):
            with self.assertRaises(FileNotFoundError):
                harness.usage_totals()

    @unittest.skipUnless(harness.T3_BINARY.is_file(), "T3 0.1.11 binary is not installed")
    def test_real_scratch_cache_totals_match_with_and_without_transcripts(self):
        host_cache = Path("/root/.t3/userdata/usage-scan-cache-v17.json")
        if not host_cache.is_file():
            self.skipTest("host usage cache is unavailable")

        with tempfile.TemporaryDirectory(prefix="t3-usage-harness-test-", ignore_cleanup_errors=True) as temporary:
            scratch = Path(temporary)
            cache_dir = scratch / "cache"
            cache_dir.mkdir()
            shutil.copy2(host_cache, cache_dir / host_cache.name)
            cache = json.loads((cache_dir / host_cache.name).read_text(encoding="utf-8"))
            codex_paths = [Path(path) for path in cache.get("files", {}) if "/.codex-profile/sessions/" in path]
            claude_paths = [Path(path) for path in cache.get("files", {}) if "/.claude-profile/projects/" in path]
            codex_copy = scratch / "codex-sessions"
            claude_copy = scratch / "claude-projects"
            transcript_roots = (
                (codex_paths, Path("/root/.codex-profile/sessions"), codex_copy),
                (claude_paths, Path("/root/.claude-profile/projects"), claude_copy),
            )
            for source_paths, source_root, destination in transcript_roots:
                for source in source_paths:
                    if source.is_file():
                        target = destination / source.relative_to(source_root)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(source, target)

            roots = {
                "/root/.codex-profile": ("CODEX_HOME", ".codex-profile"),
                "/root/.claude-profile": ("CLAUDE_CONFIG_DIR", ".claude-profile"),
            }
            parity = harness.usage_totals(
                cache_dir,
                transcript_sources={
                    ".codex-profile/sessions": codex_copy,
                    ".claude-profile/projects": claude_copy,
                },
                provider_roots=roots,
                remove_transcripts_after_query=True,
            )
            self.assertEqual(
                self._provider_model_day_totals(parity["withTranscripts"]),
                self._provider_model_day_totals(parity["withoutTranscripts"]),
            )
            codex_buckets = [
                bucket for bucket in parity["withoutTranscripts"]["buckets"]
                if bucket.get("provider") == "codex"
            ]
            self.assertTrue(codex_buckets, "Codex profile usage should survive absent transcripts")
            self.assertGreater(parity["codexCache"]["profileCacheEntries"], 0)
            self.assertEqual(
                parity["codexCache"]["profileCacheEntries"],
                parity["codexCache"]["entriesWithoutTranscripts"],
            )

    @staticmethod
    def _provider_model_day_totals(summary: dict) -> list[dict]:
        return sorted(
            ({key: bucket.get(key) for key in ("provider", "model", "day", "totals", "costUsd")}
             for bucket in summary["buckets"]),
            key=lambda item: (item["provider"], item["model"], item["day"]),
        )


if __name__ == "__main__":
    unittest.main()
