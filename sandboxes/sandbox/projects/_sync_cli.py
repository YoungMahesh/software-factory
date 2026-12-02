"""Command line for ``modal-sandbox projects sync``: copies factory payload files into a local project checkout."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from sandbox.projects._manifest import validate_repo_name
from sandbox.projects._registry import FeatureRegistry, load_registry
from sandbox.projects._sync import SyncError, SyncReport, sync_project


def add_sync_parser(commands: Any) -> None:
    parser = commands.add_parser(
        "sync",
        help="Copy the payload files of a project's installed factory packages into its checkout.",
        description=(
            "Copy the payload files (Dockerfile, compose files, workspace files, Drizzle config) of the factory "
            "packages a project has installed into its checkout, and print what changed. The files come from the "
            "installed packages in node_modules, so install dependencies first. It is explicit and idempotent: "
            "nothing runs it on install. It reads no credentials and makes no network call."
        ),
    )
    parser.add_argument("repo", help="Bare repository name of the project.")
    parser.add_argument("--dir", default=None, metavar="PATH",
                        help="The project checkout (default: ./<repo> if it exists, otherwise the current directory).")
    parser.add_argument("--check", action="store_true",
                        help="Change nothing; list payload files that differ or are missing and exit 1 if any do.")


def resolve_checkout(repo: str, directory: str | None, cwd: Path | None = None) -> Path:
    base = cwd or Path.cwd()
    if directory is not None:
        checkout = Path(directory).expanduser()
        checkout = checkout if checkout.is_absolute() else base / checkout
    else:
        checkout = base / repo if (base / repo).is_dir() else base
    if not checkout.is_dir():
        raise ValueError(f"Project checkout {checkout} is not a directory.")
    return checkout.resolve()


def render_report(report: SyncReport, *, repo: str, check: bool) -> list[str]:
    if not report.packages:
        return [f"{repo} has no factory packages installed; nothing to sync."]
    lines = ["Factory packages: " + ", ".join(
        f"{p.feature_id} {p.version}" + (f" (registry {p.registry_version})" if p.version != p.registry_version else "")
        for p in report.packages)]
    lines += [f"Note: {note}" for note in report.skipped]
    lines += [f"Note: payload file not in the registry's list, not copied: {name}" for name in report.ignored]
    for change in report.differing:
        lines.append(f"  {change.status:<8} {change.path} ({change.feature_id})")
    total, differing = len(report.changes), len(report.differing)
    if check:
        lines.append(f"{differing} of {total} payload files differ from their package version; run "
                     f"`modal-sandbox projects sync {repo}` to update them." if differing
                     else f"All {total} payload files match their package versions.")
    else:
        lines.append(f"Synced {differing} of {total} payload files." if differing
                     else f"All {total} payload files already match their package versions; nothing changed.")
    return lines


def run_sync(args: argparse.Namespace, *, registry: FeatureRegistry | None = None, cwd: Path | None = None) -> int:
    repo = validate_repo_name(args.repo)
    try:
        report = sync_project(resolve_checkout(repo, args.dir, cwd), registry or load_registry(), check=args.check)
    except SyncError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print("\n".join(render_report(report, repo=repo, check=args.check)))
    return 1 if args.check and report.differing else 0
