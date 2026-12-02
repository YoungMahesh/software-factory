"""Feature selection for create-app (ADR 0135, ADR 0137, ADR 0141).

`--db`, `--auth`, `--mobile-app` and `--skills` choose Factory Features. Every project adopts `web` and `styling`
(the starter always had its theme). A feature with a package becomes a tarball-URL dependency under its `@repo/*`
alias, computed from the registry's `distribution` block and the feature's version, never written by hand.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from sandbox.projects._registry import FeatureRegistry, RegisteredFeature


@dataclass(frozen=True)
class AdoptedFeature:
    feature_id: str
    version: str


def select_features(registry: FeatureRegistry, *, db: bool, auth: bool, mobile_app: bool, skills: bool) -> list[AdoptedFeature]:
    """The Factory Features a scaffold adopts, in registry order. `auth` needs `database` (ADR 0139)."""
    if auth and not db:
        raise ValueError(
            "--auth requires --db: authentication persists to the database (ADR 0139). "
            "Use --db with --auth, or --no-auth."
        )
    wanted = {"web", "styling"}
    wanted |= {feature for feature, chosen in (
        ("database", db), ("auth", auth), ("mobile", mobile_app), ("agent-skills", skills)) if chosen}
    unknown = wanted - set(registry.features)
    if unknown:
        raise ValueError(f"The feature registry does not list: {', '.join(sorted(unknown))}.")
    for feature_id in wanted:
        missing = set(registry.features[feature_id].requires) - wanted
        if missing:
            raise ValueError(f"Feature '{feature_id}' requires {', '.join(sorted(missing))}.")
    return [AdoptedFeature(fid, feature.version) for fid, feature in registry.features.items() if fid in wanted]


def package_dependencies(registry: FeatureRegistry, adopted: list[AdoptedFeature]) -> dict[str, str]:
    """`@repo/<service>` alias -> release tarball URL, for the adopted features that ship a package."""
    dependencies: dict[str, str] = {}
    for item in adopted:
        feature = registry.features[item.feature_id]
        url = registry.tarball_url(item.feature_id, item.version)
        if feature.alias and url:
            dependencies[feature.alias] = url
    return dependencies


def local_payload_sources(template_dir: Path, feature: RegisteredFeature) -> list[tuple[Path, str]]:
    """(source file, project-relative path) for a feature's payload in the template's own `packages/` tree."""
    if not feature.payload:
        return []
    folder = template_dir / (feature.source or "") / "payload"
    sources = []
    for path in feature.payload:
        source = folder / path
        if not source.is_file():
            raise FileNotFoundError(f"App Template is missing payload file {source} of feature '{feature.feature_id}'.")
        sources.append((source, path))
    return sources


def write_local_payload(template_dir: Path, project_dir: Path, registry: FeatureRegistry, adopted: list[AdoptedFeature]) -> list[str]:
    """Writes the adopted features' payload files from the local template, so a project is complete before any download.

    The release tarballs ship the same files. After a successful install, `projects sync` runs against the installed
    packages and replaces any file that differs, so the installed version always decides.
    """
    written = []
    for item in adopted:
        for source, path in local_payload_sources(template_dir, registry.features[item.feature_id]):
            destination = project_dir / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            written.append(path)
    return written
