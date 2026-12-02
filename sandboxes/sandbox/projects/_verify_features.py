"""Which features `verify` records, and the version each has actually applied (ADR 0135 decision 2).

The recorded version is the one installed in the project, which is what `sync` reads from `node_modules`, never
the registry's newer one for a project that is behind. The registry holds only each feature's latest version, so a
version counts as one it knows when it is a plain `major.minor.patch`, is not newer than the registry's, and the
project's dependency line is exactly the release tarball URL the registry computes for it (ADR 0141 decision 2).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sandbox.projects._registry import FeatureRegistry
from sandbox.projects._scan import DEPENDENCY_SECTIONS
from sandbox.projects._sync import InstalledPackage
from sandbox.projects._verify_report import VerifyFailure

_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


@dataclass(frozen=True)
class FeatureTarget:
    feature_id: str
    version: str


def check_request(requested: Sequence[str], registry: FeatureRegistry) -> list[str]:
    """The requested ids without repeats; one that is unknown or has no package to install is refused."""
    features = list(dict.fromkeys(item.strip() for item in requested))
    for feature_id in features:
        entry = registry.features.get(feature_id)
        if entry is None:
            raise VerifyFailure("request", f"'{feature_id}' is not a factory feature. Known: {', '.join(registry.features)}.")
        if entry.alias is None:
            raise VerifyFailure("request", f"'{feature_id}' has no package, so there is no installed version to verify or record.")
    return features


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _declared_specs(checkout: Path, package: InstalledPackage) -> set[str]:
    specs: set[str] = set()
    for where in package.declared_in:
        try:
            data = json.loads((checkout / where / "package.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise VerifyFailure("features", f"Cannot read {where}/package.json: {exc}") from None
        for section in DEPENDENCY_SECTIONS:
            block = data.get(section)
            if isinstance(block, dict) and package.alias in block:
                specs.add(str(block[package.alias]))
    return specs


def select_targets(
    requested: Sequence[str], packages: Sequence[InstalledPackage], registry: FeatureRegistry, checkout: Path,
) -> list[FeatureTarget]:
    """The features to verify and their installed versions. With none requested, every installed factory package."""
    installed = {package.feature_id: package for package in packages}
    if requested:
        missing = [feature for feature in requested if feature not in installed]
        if missing:
            raise VerifyFailure("features", f"{', '.join(missing)} not installed in the project: no `@repo/<service>` "
                                "dependency of the factory's package resolves in node_modules.")
        chosen = list(requested)
    else:
        chosen = [feature for feature in registry.features if feature in installed]
        if not chosen:
            raise VerifyFailure("features", "The project has no factory packages installed, so there is nothing to record.")
    targets: list[FeatureTarget] = []
    for feature_id in chosen:
        package = installed[feature_id]
        version, latest = package.version, registry.features[feature_id].version
        if not _SEMVER.fullmatch(version):
            raise VerifyFailure("features", f"{package.alias} has installed version {version!r}, not major.minor.patch.")
        if _key(version) > _key(latest):
            raise VerifyFailure("features", f"{package.alias} {version} is newer than the registry's {latest}; "
                                "update this factory checkout before verifying it.")
        expected = registry.tarball_url(feature_id, version)
        if expected is None:
            raise VerifyFailure("features", "The registry has no `distribution` block, so installed versions cannot be checked.")
        specs = _declared_specs(checkout, package)
        if specs != {expected}:
            raise VerifyFailure("features", f"{package.alias} {version} is not the factory's release: its dependency line "
                                f"must be exactly {expected}.")
        targets.append(FeatureTarget(feature_id, version))
    return targets
