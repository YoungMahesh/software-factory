"""Verify every Docker-built and root pnpm workspace lockfile matches its package manifests."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
IMAGES_WORKFLOW = ROOT / ".github" / "workflows" / "images.yml"
PNPM = shutil.which("pnpm")


def _docker_contexts() -> list[str]:
    workflow = yaml.safe_load(IMAGES_WORKFLOW.read_text(encoding="utf-8"))
    contexts: set[str] = set()
    for job in workflow["jobs"].values():
        for entry in job.get("strategy", {}).get("matrix", {}).get("include", ()):
            if "context" in entry:
                contexts.add(entry["context"])
        for step in job.get("steps", ()):
            context = step.get("with", {}).get("context")
            if context:
                contexts.add(context)
    return sorted(contexts)


def _locked_workspaces() -> list[Path]:
    workspaces = {
        (ROOT / context).resolve()
        for context in _docker_contexts()
        if (ROOT / context / "pnpm-lock.yaml").is_file()
    }
    if (ROOT / "pnpm-lock.yaml").is_file():
        workspaces.add(ROOT.resolve())
    return sorted(workspaces, key=lambda path: str(path.relative_to(ROOT)) if path != ROOT else ".")


def _copy_workspace_manifests(workspace: Path, dest: Path) -> None:
    for filename in ("package.json", "pnpm-workspace.yaml", "pnpm-lock.yaml"):
        src = workspace / filename
        if src.is_file():
            shutil.copy2(src, dest / filename)
    config = yaml.safe_load((workspace / "pnpm-workspace.yaml").read_text(encoding="utf-8"))
    for pattern in config.get("packages", ()):
        if pattern.startswith("!"):
            continue
        for member in workspace.glob(pattern):
            manifest = member / "package.json"
            if manifest.is_file():
                rel = manifest.relative_to(workspace)
                (dest / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(manifest, dest / rel)


def test_locked_image_contexts_are_discovered():
    discovered = {
        "." if path == ROOT.resolve() else str(path.relative_to(ROOT))
        for path in _locked_workspaces()
    }
    assert {".", "dashboard", "resource-plane"} <= discovered


@pytest.mark.skipif(PNPM is None, reason="pnpm is required")
@pytest.mark.parametrize(
    "workspace",
    _locked_workspaces(),
    ids=lambda path: "." if path == ROOT.resolve() else str(path.relative_to(ROOT)),
)
def test_pnpm_lockfile_matches_workspace_manifests(workspace: Path, tmp_path: Path):
    _copy_workspace_manifests(workspace, tmp_path)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "COREPACK_HOME": os.environ.get("COREPACK_HOME") or str(Path.home() / ".cache/node/corepack"),
        "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0",
        "CI": "true",
    }
    result = subprocess.run(
        [
            PNPM,
            "install",
            "--frozen-lockfile",
            "--lockfile-only",
            "--offline",
            "--config.manage-package-manager-versions=false",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
