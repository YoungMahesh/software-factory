"""Runs the Local Factory dev runner's Node unit tests (scripts/dev/*.test.mjs, ADR 0131) under pytest."""

from pathlib import Path
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNNER_DIR = REPO_ROOT / "scripts" / "dev"


class TestDevRunner(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the dev runner tests")
    def test_runner_unit_tests_pass(self):
        tests = sorted(str(path) for path in RUNNER_DIR.glob("*.test.mjs"))
        self.assertTrue(tests, "expected scripts/dev/*.test.mjs")
        result = subprocess.run(["node", "--test", *tests], cwd=REPO_ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout[-4000:] + result.stderr[-2000:])

    def test_root_dev_script_starts_the_runner_and_resources_moved(self):
        import json

        scripts = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["scripts"]
        self.assertEqual(scripts["dev"], "node scripts/dev.mjs")
        self.assertEqual(scripts["dev:resources"], "pnpm --filter @repo/web dev")
        self.assertTrue((REPO_ROOT / "scripts" / "dev.mjs").is_file())

    def test_provider_clis_are_pinned_workspace_dev_dependencies(self):
        import json

        pinned = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))["devDependencies"]
        dockerfile = (REPO_ROOT / "sandboxes" / "Dockerfile").read_text(encoding="utf-8")
        for package in ("@openai/codex", "@anthropic-ai/claude-code"):
            self.assertRegex(pinned[package], r"^\d+\.\d+\.\d+$", f"{package} must be an exact pin")
            self.assertIn(f"{package}@{pinned[package]}", dockerfile, f"{package} pin must match sandboxes/Dockerfile")
        self.assertIn(f"sops/releases/download/v{self._sops_version()}/", dockerfile)

    def _sops_version(self) -> str:
        import re

        source = (RUNNER_DIR / "sops.mjs").read_text(encoding="utf-8")
        match = re.search(r'SOPS_VERSION = "([\d.]+)"', source)
        self.assertIsNotNone(match)
        return match.group(1)


if __name__ == "__main__":
    unittest.main()
