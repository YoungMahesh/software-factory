"""The fixed checklist of a Comparison (ADR 0142 decision 1): what the factory owns, one area per kind of thing."""

from __future__ import annotations

from dataclasses import dataclass

from sandbox.projects._registry import FeatureRegistry


@dataclass(frozen=True)
class Area:
    area_id: str
    covers: str
    package_alias: str | None = None  # the `@repo/<name>` a package area is named after


AREAS: tuple[Area, ...] = (
    Area("web", "The web package: the /api/health handler and the shared types.", "web"),
    Area("db", "The database package: connection settings, the Drizzle client, migrations and the health check.", "db"),
    Area("auth", "The authentication package: sign-in, the sign-up policy, its tables and migrations.", "auth"),
    Area("storage", "The object-storage package: the S3 client, the health probe and the local storage definition.",
         "storage"),
    Area("styling", "The styling package: the design tokens and the Tailwind theme.", "styling"),
    Area("template", "The starter template: the layout of the app, its routes, structure and scaffolding conventions."),
    Area("payload", "The payload files: Dockerfile, .dockerignore, compose files and the workspace file."),
    Area("skills", "The agent skills a project carries for its coding agents."),
    Area("docs", "The documentation a project ships: README, guides and decision records."),
    Area("tooling", "The tooling conventions: package manager, scripts, linting, typechecking, testing and CI."),
)
AREA_IDS: tuple[str, ...] = tuple(area.area_id for area in AREAS)


def package_of(area: Area, registry: FeatureRegistry) -> tuple[str | None, str | None]:
    """The registry's package name and version for a package area, or (None, None) for any other area."""
    for feature in registry.features.values():
        if area.package_alias and feature.alias == f"@repo/{area.package_alias}":
            return feature.package, feature.version
    return None, None


def areas_as_dicts(registry: FeatureRegistry) -> list[dict[str, str | None]]:
    rows = []
    for area in AREAS:
        package, version = package_of(area, registry)
        rows.append({"area": area.area_id, "covers": area.covers, "package": package, "version": version})
    return rows
