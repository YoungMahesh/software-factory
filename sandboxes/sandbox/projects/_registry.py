"""Factory Feature registry: the ids, versions and recognized client libraries in app-template/features.json."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from sandbox.config import resolve_factory_root

REGISTRY_FILE = "features.json"
DEFAULT_SANDBOX_TEMPLATE_DIR = Path("/opt/app-template")


class FeatureRegistryError(ValueError):
    """The feature registry is missing or malformed."""


@dataclass(frozen=True)
class RegisteredFeature:
    feature_id: str
    version: str
    package: str | None
    requires: tuple[str, ...]
    libraries: tuple[str, ...]
    payload: tuple[str, ...] = ()
    source: str | None = None

    @property
    def alias(self) -> str | None:
        """The `@repo/<service>` name project source imports once the package is adopted (ADR 0137)."""
        if not self.package:
            return None
        return "@repo/" + self.package.rsplit("/", 1)[-1]

    @property
    def package_dir(self) -> str | None:
        """The directory name under `packages/`, which names the release tag and the tarball (ADR 0141)."""
        return self.source.rsplit("/", 1)[-1] if self.source else None


@dataclass(frozen=True)
class Distribution:
    """Where the packages are released (ADR 0141, decision 2): a GitHub Release asset per package version."""

    repository: str
    tag_template: str
    asset_template: str

    def tarball_url(self, package_dir: str, version: str) -> str:
        fill = lambda template: template.replace("{name}", package_dir).replace("{version}", version)  # noqa: E731
        return f"https://github.com/{self.repository}/releases/download/{fill(self.tag_template)}/{fill(self.asset_template)}"


@dataclass(frozen=True)
class FeatureRegistry:
    features: dict[str, RegisteredFeature]
    distribution: Distribution | None = None

    def tarball_url(self, feature_id: str) -> str:
        """The URL a project's package.json uses for the feature's package, computed from the registry's version."""
        feature = self.features[feature_id]
        if self.distribution is None or feature.package_dir is None:
            raise FeatureRegistryError(f"Feature '{feature_id}' has no released package to depend on.")
        return self.distribution.tarball_url(feature.package_dir, feature.version)

    def __contains__(self, feature_id: object) -> bool:
        return feature_id in self.features

    def detectable(self) -> list[RegisteredFeature]:
        """Features whose use can be read from code: those that list recognized client libraries."""
        return [feature for feature in self.features.values() if feature.libraries]


def parse_registry(content: str) -> FeatureRegistry:
    try:
        raw = json.loads(content)
        features: dict[str, RegisteredFeature] = {}
        for feature_id, entry in raw["features"].items():
            features[str(feature_id)] = RegisteredFeature(
                feature_id=str(feature_id),
                version=str(entry["version"]),
                package=entry.get("package"),
                requires=tuple(entry.get("requires") or ()),
                libraries=tuple(entry.get("libraries") or ()),
                payload=tuple(entry.get("payload") or ()),
                source=entry.get("source"),
            )
        block = raw.get("distribution")
        distribution = None
        if block is not None:
            if block["type"] != "github-release":
                raise KeyError(f"unsupported distribution type {block['type']!r}")
            distribution = Distribution(
                repository=str(block["repository"]), tag_template=str(block["tagTemplate"]),
                asset_template=str(block["assetTemplate"]),
            )
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
        raise FeatureRegistryError(f"Feature registry {REGISTRY_FILE} is malformed: {exc}") from exc
    if not features:
        raise FeatureRegistryError(f"Feature registry {REGISTRY_FILE} lists no features.")
    return FeatureRegistry(features, distribution)


def load_registry(template_dir: Path | None = None) -> FeatureRegistry:
    """Reads the registry from an explicit directory, APP_TEMPLATE_DIR, the factory root or the sandbox image."""
    candidates: list[Path] = []
    if template_dir is not None:
        candidates.append(template_dir)
    if os.environ.get("APP_TEMPLATE_DIR"):
        candidates.append(Path(os.environ["APP_TEMPLATE_DIR"]).expanduser())
    candidates.append(resolve_factory_root() / "app-template")
    candidates.append(DEFAULT_SANDBOX_TEMPLATE_DIR)
    for candidate in candidates:
        path = candidate / REGISTRY_FILE
        if path.is_file():
            return parse_registry(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(
        f"Feature registry not found. Expected app-template/{REGISTRY_FILE} under the factory root, "
        f"APP_TEMPLATE_DIR, or {DEFAULT_SANDBOX_TEMPLATE_DIR}."
    )
