"""Shared repository bootstrap declaration and host-image agreement."""

from __future__ import annotations

import os
import re
from pathlib import Path

from shared import repo_bootstrap
from shared.image import NODE_MAJOR, PNPM_VERSION, PYTHON_VERSION

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "sandboxes/automation-runtime/Dockerfile"
DOCKERIGNORE = ROOT / "sandboxes/automation-runtime/Dockerfile.dockerignore"
STARTUP = ROOT / "sandboxes/shared/startup.sh"


def test_plan_comes_from_the_shared_declaration():
    assert [row.name for row in repo_bootstrap.PLAN] == ["pnpm", "npm", "python"]
    assert repo_bootstrap.PLAN[0].argv == ("pnpm", "install")
    assert repo_bootstrap.PLAN[1].argv == ("npm", "install")
    assert repo_bootstrap.PLAN[2].argv[0:2] == ("uv", "pip")
    assert ".venv/bin/python" in repo_bootstrap.PLAN[2].argv


def test_plan_selects_pnpm_over_npm_and_python_into_a_venv(tmp_path):
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "pnpm-lock.yaml").write_text("")
    assert [row.name for row in repo_bootstrap.plan_for(tmp_path)] == ["pnpm"]

    (tmp_path / "pnpm-lock.yaml").unlink()
    (tmp_path / "package.json").unlink()
    (tmp_path / "requirements.txt").write_text("fastapi\n")
    assert [row.name for row in repo_bootstrap.plan_for(tmp_path)] == ["python"]

    (tmp_path / "requirements.txt").unlink()
    assert repo_bootstrap.plan_for(tmp_path) == []


def test_cli_runs_the_selected_commands_through_their_real_executables(
    tmp_path, monkeypatch
):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "requirements.txt").write_text("fastapi\n")
    logs = tmp_path / "commands.log"
    binaries = tmp_path / "bin"
    binaries.mkdir()
    script = binaries / "uv"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "uv $*" >> {logs}\n'
        'if [ "$1" = venv ]; then mkdir -p .venv/bin; : > .venv/bin/python; fi\n',
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{binaries}{os.pathsep}{os.environ.get('PATH', '')}")

    assert repo_bootstrap.run(root) == 0

    commands = logs.read_text().splitlines()
    assert commands == [
        "uv venv --seed .venv",
        "uv pip install --python .venv/bin/python -r requirements.txt",
    ]


def test_development_startup_delegates_to_the_shared_declaration():
    script = STARTUP.read_text(encoding="utf-8")

    assert 'repo-bootstrap --directory "$TARGET_DIR"' in script
    for copied in ("pnpm-lock.yaml", "pnpm install", "npm install", "requirements.txt"):
        assert copied not in script


def test_automation_runtime_image_declares_the_same_tooling_pins():
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    node = re.search(r"^ARG NODE_MAJOR=(.+)$", dockerfile, re.MULTILINE)
    pnpm = re.search(r"^ARG PNPM_VERSION=(.+)$", dockerfile, re.MULTILINE)
    python = re.search(r"^ARG PYTHON_VERSION=(.+)$", dockerfile, re.MULTILINE)

    assert node is not None and int(node.group(1)) == NODE_MAJOR
    assert pnpm is not None and pnpm.group(1) == PNPM_VERSION
    assert python is not None and python.group(1) == PYTHON_VERSION
    assert "FROM node:${NODE_MAJOR}-bookworm-slim AS node" in dockerfile
    assert "FROM python:${PYTHON_VERSION}-slim-bookworm AS base" in dockerfile
    assert "COPY --from=node /usr/local/bin/node /usr/local/bin/node" in dockerfile
    assert "npm install --global pnpm@${PNPM_VERSION}" in dockerfile
    assert "UV_INSTALL_DIR=/usr/local/bin" in dockerfile
    assert (
        "COPY sandboxes/shared/repo_bootstrap.py /usr/local/bin/repo-bootstrap"
        in dockerfile
    )
    assert "chmod 0755 /usr/local/bin/repo-bootstrap" in dockerfile
