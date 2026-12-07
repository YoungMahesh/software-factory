#!/usr/bin/env python3
"""The repository dependency bootstrap shared by Development Sandboxes and host verification.

``PLAN`` is the single declaration. ``startup.sh`` runs the installed
``repo-bootstrap`` command after cloning, and the automation runtime runs the
same command inside a credential-free stage container before a verification
agent starts. Neither path keeps its own package-manager rules.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

VERSION = "1"


@dataclass(frozen=True)
class BootstrapCommand:
    """One dependency install selected by the repository's manifest files."""

    name: str
    when_files: tuple[str, ...]
    argv: tuple[str, ...]
    excludes: tuple[str, ...] = ()
    prepare: tuple[tuple[str, ...], ...] = ()
    env: tuple[tuple[str, str], ...] = ()
    hint: str = ""


PLAN: tuple[BootstrapCommand, ...] = (
    BootstrapCommand(
        name="pnpm",
        when_files=("pnpm-lock.yaml",),
        argv=("pnpm", "install"),
        env=(("NODE_OPTIONS", "--max-old-space-size=4096"),),
        hint="pnpm install",
    ),
    BootstrapCommand(
        name="npm",
        when_files=("package.json",),
        excludes=("pnpm-lock.yaml",),
        argv=("npm", "install"),
        env=(("NODE_OPTIONS", "--max-old-space-size=4096"),),
        hint="npm install",
    ),
    BootstrapCommand(
        name="python",
        when_files=("requirements.txt",),
        prepare=(("uv", "venv", "--seed", ".venv"),),
        argv=(
            "uv",
            "pip",
            "install",
            "--python",
            ".venv/bin/python",
            "-r",
            "requirements.txt",
        ),
        hint="uv pip install into .venv",
    ),
)


def present_files(directory: str | Path) -> set[str]:
    root = Path(directory)
    return {row.name for row in root.iterdir() if row.is_file()}


def plan_for(directory: str | Path) -> list[BootstrapCommand]:
    files = present_files(directory)
    return [
        command
        for command in PLAN
        if any(name in files for name in command.when_files)
        and not any(name in files for name in command.excludes)
    ]


def _environment(extra: tuple[tuple[str, str], ...]) -> dict[str, str]:
    env = dict(os.environ)
    for key, value in extra:
        env[key] = (
            f"{value} {env[key]}" if key == "NODE_OPTIONS" and env.get(key) else value
        )
    return env


def run(directory: str | Path) -> int:
    root = Path(directory)
    for command in plan_for(root):
        if command.prepare and not (root / ".venv" / "bin" / "python").exists():
            print(f"repo-bootstrap: preparing {command.name} environment", flush=True)
            subprocess.run(
                list(command.prepare[0]),
                cwd=root,
                env=_environment(command.env),
                check=True,
            )
        print(f"repo-bootstrap: {command.hint}", flush=True)
        subprocess.run(
            list(command.argv),
            cwd=root,
            env=_environment(command.env),
            check=True,
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args:
        print(f"repo-bootstrap {VERSION}")
        return 0
    directory = "."
    if "--directory" in args:
        index = args.index("--directory")
        if index + 1 >= len(args):
            print("repo-bootstrap: --directory requires a path", file=sys.stderr)
            return 2
        directory = args[index + 1]
    if not Path(directory).is_dir():
        print(f"repo-bootstrap: {directory} is not a directory", file=sys.stderr)
        return 2
    try:
        return run(directory)
    except (OSError, subprocess.CalledProcessError) as error:
        print(
            f"repo-bootstrap: dependency installation failed: {error}", file=sys.stderr
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
