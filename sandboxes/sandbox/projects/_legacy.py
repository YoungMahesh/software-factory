"""One-time translation of `app-template` manifest entries into feature entries (ADR 0135, decision 5)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sandbox.config import resolve_factory_root
from sandbox.config_store import ConfigStoreError
from sandbox.projects._manifest import (
    ProjectManifestError,
    ProjectManifestStore,
    validate_repo_name,
)
from sandbox.projects._registry import FeatureRegistry

LEGACY_FEATURE_ID = "app-template"
TEMPLATE_DIR = "app-template"

# Where each feature's content lived in an App Template Release tree. A release contained a feature
# when the tag tree has files under one of its paths. `object-storage` had no template content.
_TREE_MARKERS: dict[str, tuple[str, ...]] = {
    "web": ("base/",),
    "styling": ("packages/theme/",),
    "database": ("apps/web/overlay-db/",),
    "auth": ("apps/web/overlay-auth/",),
    "mobile": ("apps/mobile/",),
    "agent-skills": ("skills-starter/",),
}


class LegacyMigrationError(ValueError):
    """An `app-template` entry cannot be translated."""


def release_tag(version: str) -> str:
    return f"{TEMPLATE_DIR}/v{version}"


def tag_tree_paths(tag: str, factory_root: Path | None = None) -> list[str]:
    """Paths under app-template/ in the immutable release tag, relative to app-template/."""
    root = factory_root or resolve_factory_root()
    command = ["git", "-C", str(root), "ls-tree", "-r", "--name-only", f"refs/tags/{tag}", "--", TEMPLATE_DIR]
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise LegacyMigrationError(f"Cannot run git to read release tag '{tag}': {exc}") from exc
    if done.returncode:
        raise LegacyMigrationError(
            f"Release tag '{tag}' was not found in {root}. Fetch the factory repository's tags and retry."
        )
    prefix = TEMPLATE_DIR + "/"
    return [line.removeprefix(prefix) for line in done.stdout.splitlines() if line.startswith(prefix)]


def contained_features(paths: list[str], registry: FeatureRegistry) -> list[str]:
    """Registered feature ids whose content appears in a release tree, in registry order."""
    return [
        feature_id for feature_id in registry.features
        if any(path.startswith(marker) for marker in _TREE_MARKERS.get(feature_id, ()) for path in paths)
    ]


@dataclass(frozen=True)
class MigrationOutcome:
    repo: str
    status: str  # "migrated", "unchanged" or "error"
    added: tuple[str, ...] = ()
    message: str = ""


@dataclass
class MigrationReport:
    outcomes: list[MigrationOutcome] = field(default_factory=list)

    @property
    def failed(self) -> bool:
        return any(outcome.status == "error" for outcome in self.outcomes)


def migrate_manifests(
    manifests: ProjectManifestStore,
    registry: FeatureRegistry,
    *,
    repos: list[str] | None = None,
    dry_run: bool = False,
    read_tree: Callable[[str], list[str]] = tag_tree_paths,
) -> MigrationReport:
    """Rewrite each `app-template` entry into the entries of the features that release contained.

    Each new entry keeps the legacy `verified_commit` and takes the release version, which was the
    version of every feature in that release. Manifests without the legacy entry are not written,
    other entries are never changed, and a repeat run does nothing.
    """
    report = MigrationReport()
    names = [validate_repo_name(repo) for repo in repos] if repos else manifests.connected_repos()
    trees: dict[str, list[str]] = {}

    def translate(entry: dict[str, Any]) -> dict[str, dict[str, Any]]:
        version = entry["version"]
        tag = release_tag(version)
        if tag not in trees:
            trees[tag] = read_tree(tag)
        features = contained_features(trees[tag], registry)
        if not features:
            raise LegacyMigrationError(f"Release tag '{tag}' contains no registered feature content.")
        return {
            feature_id: {"version": version, "verified_commit": entry["verified_commit"]}
            for feature_id in features
        }

    for repo in names:
        try:
            stored, manifest = manifests.read(repo)
            if stored is None or manifest is None:
                report.outcomes.append(MigrationOutcome(repo, "error", message="not a connected Factory Project"))
                continue
            legacy = manifest.features.get(LEGACY_FEATURE_ID)
            if legacy is None:
                report.outcomes.append(MigrationOutcome(repo, "unchanged"))
                continue
            if dry_run:
                added = [key for key in translate(legacy) if key not in manifest.features]
            else:
                written = manifests.translate_feature(repo, LEGACY_FEATURE_ID, translate)
                added = list(written or {})
            report.outcomes.append(MigrationOutcome(repo, "migrated", tuple(added)))
        except (LegacyMigrationError, ProjectManifestError, ConfigStoreError, OSError) as exc:
            report.outcomes.append(MigrationOutcome(repo, "error", message=str(exc)))
    return report
