"""Command bodies for `projects detect` and `projects migrate-manifests`, with every external seam injected."""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path

from sandbox.projects._detect import DetectionReport, build_report, report_as_dict
from sandbox.projects._github import ProjectGitHubError, RemoteProjectRevision
from sandbox.projects._legacy import migrate_manifests
from sandbox.projects._manifest import ProjectManifestStore
from sandbox.projects._registry import FeatureRegistry
from sandbox.projects._report import render_detection, render_migration
from sandbox.projects._scan import scan_checkout


def detect_project(
    *, owner: str, repo: str, revision: RemoteProjectRevision, manifests: ProjectManifestStore,
    registry: FeatureRegistry, fetch: Callable[[str, Path], object],
) -> DetectionReport:
    """Scan the default branch's commit and compare it with the manifest. Writes nothing to GitHub or the store."""
    if not revision.commit_sha:
        raise ProjectGitHubError(f"{owner}/{repo} has no commits on its default branch; nothing to detect.")
    _, manifest = manifests.read(repo)
    with tempfile.TemporaryDirectory(prefix="factory-detect-") as scratch:
        checkout = Path(scratch)
        fetch(revision.commit_sha, checkout)
        used = scan_checkout(checkout)
    return build_report(
        repository=f"{owner}/{repo}", default_branch=revision.default_branch, commit=revision.commit_sha,
        manifest=manifest, registry=registry, used=used,
    )


def run_detect(*, as_json: bool, **kwargs) -> int:
    report = detect_project(**kwargs)
    print(json.dumps(report_as_dict(report), indent=2) if as_json else render_detection(report))
    return 0


def run_migrate(*, manifests: ProjectManifestStore, registry: FeatureRegistry, repos: list[str] | None,
                dry_run: bool) -> int:
    report = migrate_manifests(manifests, registry, repos=repos or None, dry_run=dry_run)
    print(render_migration(report, dry_run=dry_run))
    return 1 if report.failed else 0
