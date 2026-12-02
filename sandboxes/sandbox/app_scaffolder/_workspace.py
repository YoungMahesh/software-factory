"""Filesystem and Git helpers for materializing a project workspace."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

_STANDALONE_ALLOWED_ENTRIES = {".git", ".gitignore"}


def validate_target_dir(project_dir: Path, force: bool) -> bool:
    """Checks directory safety and returns True if an existing .git directory should be reused."""
    if not project_dir.exists():
        return False
    if not project_dir.is_dir():
        raise ValueError(f"Target path exists and is not a directory: {project_dir}")

    entries = {p.name for p in project_dir.iterdir()}
    has_git = ".git" in entries
    if not entries or entries <= _STANDALONE_ALLOWED_ENTRIES:
        return has_git
    if not force:
        raise ValueError(
            f"Target directory '{project_dir}' already contains files. Pass --force to overwrite."
        )
    return has_git


def copy_tree(src: Path, dest: Path, *, merge_gitignore: bool = False) -> None:
    """Recursively copies template files while optionally merging existing .gitignore entries."""
    if not src.exists():
        return
    if src.is_dir():
        dest.mkdir(parents=True, exist_ok=True)
        for entry in sorted(src.iterdir(), key=lambda p: p.name):
            copy_tree(entry, dest / entry.name, merge_gitignore=merge_gitignore)
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    if merge_gitignore and src.name == ".gitignore" and dest.is_file():
        existing_lines = dest.read_text(encoding="utf-8").splitlines()
        template_lines = src.read_text(encoding="utf-8").splitlines()
        merged = list(template_lines)
        template_entries = {line.strip() for line in template_lines if line.strip() and not line.strip().startswith("#")}
        sandbox_only = [
            line
            for line in existing_lines
            if line.strip() and not line.strip().startswith("#") and line.strip() not in template_entries
        ]
        if sandbox_only:
            merged.extend(["", "# Preserved workspace ignores", *sandbox_only])
        dest.write_text("\n".join(merged) + "\n", encoding="utf-8")
        return
    shutil.copy2(src, dest)


def has_git_identity(project_dir: Path) -> bool:
    """Returns True if git user.name and user.email are available for creating commits."""
    if os.environ.get("GIT_AUTHOR_NAME") and os.environ.get("GIT_AUTHOR_EMAIL"):
        return True
    name_res = subprocess.run(["git", "-C", str(project_dir), "config", "user.name"], capture_output=True, text=True, check=False)
    email_res = subprocess.run(["git", "-C", str(project_dir), "config", "user.email"], capture_output=True, text=True, check=False)
    return bool(name_res.stdout.strip() and email_res.stdout.strip())


def initialize_git_repo(project_dir: Path, reused_existing_git: bool) -> tuple[bool, bool]:
    """Initializes git (unless already initialized) and commits scaffolded files when identity is configured."""
    if not shutil.which("git"):
        return False, False
    if not reused_existing_git:
        init_res = subprocess.run(["git", "init", "-b", "main", str(project_dir)], capture_output=True, text=True, check=False)
        if init_res.returncode != 0:
            subprocess.run(["git", "init", str(project_dir)], capture_output=True, text=True, check=True)
    subprocess.run(["git", "-C", str(project_dir), "add", "-A"], capture_output=True, text=True, check=True)
    if not has_git_identity(project_dir):
        return True, False
    status_res = subprocess.run(["git", "-C", str(project_dir), "status", "--porcelain"], capture_output=True, text=True, check=True)
    if not status_res.stdout.strip():
        return True, False
    commit_res = subprocess.run(
        ["git", "-C", str(project_dir), "commit", "-m", "feat: initial commit from create-app"],
        capture_output=True,
        text=True,
        check=False,
    )
    return True, commit_res.returncode == 0
