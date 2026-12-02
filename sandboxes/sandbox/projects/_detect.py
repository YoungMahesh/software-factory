"""Read-only detection of the services a project's code uses, and the state of its manifest (ADR 0138)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from sandbox.projects._legacy import LEGACY_FEATURE_ID
from sandbox.projects._manifest import ProjectManifest
from sandbox.projects._registry import FeatureRegistry

# Name fragments that suggest a library is a database, authentication or storage client the registry
# does not know. They only decide what is reported to the operator; nothing is ever counted as evidence.
_HINTS: dict[str, frozenset[str]] = {
    "database": frozenset({
        "sql", "sqlite", "sqlite3", "postgres", "postgresql", "mysql", "mysql2", "mariadb", "mongodb",
        "mongoose", "redis", "ioredis", "prisma", "sequelize", "supabase", "dynamodb", "cassandra",
        "couchbase", "neo4j", "firestore", "orm",
    }),
    "auth": frozenset({
        "auth", "oauth", "oidc", "passport", "clerk", "jwt", "jsonwebtoken", "auth0", "firebase", "cognito",
    }),
    "object-storage": frozenset({
        "s3", "gcs", "storage", "bucket", "blob", "cloudinary", "uploadthing", "r2",
    }),
}
_TOKEN_SPLIT = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class ServiceEvidence:
    feature: str
    adopted: bool
    libraries: tuple[str, ...]
    files: tuple[str, ...]


@dataclass(frozen=True)
class UnrecognizedLibrary:
    library: str
    suggested_feature: str | None
    files: tuple[str, ...]


@dataclass(frozen=True)
class DetectionReport:
    repository: str
    connected: bool
    default_branch: str | None
    commit: str | None
    services: tuple[ServiceEvidence, ...] = ()
    adopted: tuple[dict[str, Any], ...] = ()
    stale: tuple[dict[str, Any], ...] = ()
    behind: tuple[dict[str, Any], ...] = ()
    unrecognized_libraries: tuple[UnrecognizedLibrary, ...] = ()
    legacy_entries: tuple[str, ...] = ()
    unknown_entries: tuple[str, ...] = field(default=())


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _suggest(library: str, registry: FeatureRegistry) -> str | None:
    tokens = {token for token in _TOKEN_SPLIT.split(library.lower()) if token}
    for feature, hints in _HINTS.items():
        if feature in registry and tokens & hints:
            return feature
    return None


def build_report(
    *, repository: str, default_branch: str | None, commit: str | None,
    manifest: ProjectManifest | None, registry: FeatureRegistry, used: dict[str, list[str]],
) -> DetectionReport:
    """Combine what the code uses (`used`: library -> importing files) with the manifest and registry."""
    entries = manifest.features if manifest else {}
    services: list[ServiceEvidence] = []
    recognized: set[str] = set()
    for feature in registry.detectable():
        known = set(feature.libraries) | ({feature.alias} if feature.alias else set())
        recognized |= known
        present = sorted(known & used.keys())
        if present:
            files = sorted({path for library in present for path in used[library]})
            services.append(ServiceEvidence(feature.feature_id, feature.feature_id in entries,
                                            tuple(present), tuple(files)))
    evidenced = {service.feature for service in services}

    adopted: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    behind: list[dict[str, Any]] = []
    detectable = {feature.feature_id for feature in registry.detectable()}
    for feature_id, entry in entries.items():
        if feature_id == LEGACY_FEATURE_ID or feature_id not in registry:
            continue
        latest = registry.features[feature_id].version
        is_behind = _version_key(entry["version"]) < _version_key(latest)
        adopted.append({"feature": feature_id, "version": entry["version"],
                        "verified_commit": entry["verified_commit"], "latest": latest, "behind": is_behind})
        if is_behind:
            behind.append({"feature": feature_id, "recorded": entry["version"], "latest": latest})
        if feature_id in detectable and feature_id not in evidenced:
            stale.append({"feature": feature_id, "version": entry["version"],
                          "verified_commit": entry["verified_commit"]})

    unrecognized = [
        UnrecognizedLibrary(library, _suggest(library, registry), tuple(files))
        for library, files in used.items()
        if library not in recognized and not library.startswith(("@repo/", "@types/")) and _suggest(library, registry)
    ]
    return DetectionReport(
        repository=repository, connected=manifest is not None, default_branch=default_branch, commit=commit,
        services=tuple(services), adopted=tuple(adopted), stale=tuple(stale), behind=tuple(behind),
        unrecognized_libraries=tuple(unrecognized),
        legacy_entries=(LEGACY_FEATURE_ID,) if LEGACY_FEATURE_ID in entries else (),
        unknown_entries=tuple(key for key in entries if key != LEGACY_FEATURE_ID and key not in registry),
    )


def report_as_dict(report: DetectionReport) -> dict[str, Any]:
    return {
        "repository": report.repository,
        "connected": report.connected,
        "default_branch": report.default_branch,
        "commit": report.commit,
        "services": [
            {"feature": s.feature, "adopted": s.adopted, "libraries": list(s.libraries), "files": list(s.files)}
            for s in report.services
        ],
        "adopted": list(report.adopted),
        "stale": list(report.stale),
        "behind": list(report.behind),
        "unrecognized_libraries": [
            {"library": u.library, "suggested_feature": u.suggested_feature, "files": list(u.files)}
            for u in report.unrecognized_libraries
        ],
        "legacy_entries": list(report.legacy_entries),
        "unknown_entries": list(report.unknown_entries),
    }
