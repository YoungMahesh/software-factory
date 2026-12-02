"""Operator-facing text for `projects detect` and `projects migrate-manifests`."""

from __future__ import annotations

from sandbox.projects._detect import DetectionReport
from sandbox.projects._legacy import MigrationReport

_SHOWN_FILES = 3


def _files(files: tuple[str, ...]) -> str:
    shown = ", ".join(files[:_SHOWN_FILES])
    return shown + (f" and {len(files) - _SHOWN_FILES} more" if len(files) > _SHOWN_FILES else "")


def render_detection(report: DetectionReport) -> str:
    lines = [f"{report.repository} @ {report.default_branch} {(report.commit or '')[:12]}".rstrip()]
    if not report.connected:
        lines.append("Not connected: run `modal-sandbox projects connect` to register it before recording features.")
    lines.append("")
    lines.append("Services evidenced by code (recognized client library declared and imported by non-test source):")
    if report.services:
        for service in report.services:
            state = "adopted" if service.adopted else "not adopted"
            lines.append(f"  {service.feature} ({state}): {', '.join(service.libraries)}")
            lines.append(f"    {_files(service.files)}")
    else:
        lines.append("  none")
    lines.append("")
    lines.append("Adopted features:")
    if report.adopted:
        for entry in report.adopted:
            suffix = f" (behind {entry['latest']})" if entry["behind"] else ""
            lines.append(f"  {entry['feature']} {entry['version']} verified at {entry['verified_commit'][:12]}{suffix}")
    else:
        lines.append("  none")
    if report.stale:
        lines.append("")
        lines.append("Stale entries (recorded, but no evidence in code):")
        lines.extend(f"  {entry['feature']} {entry['version']}" for entry in report.stale)
    if report.behind:
        lines.append("")
        lines.append("Behind the registry:")
        lines.extend(f"  {entry['feature']} {entry['recorded']} -> {entry['latest']}" for entry in report.behind)
    if report.unrecognized_libraries:
        lines.append("")
        lines.append("Unrecognized libraries (not in the registry; classify them yourself):")
        for item in report.unrecognized_libraries:
            hint = f" (looks like {item.suggested_feature})" if item.suggested_feature else ""
            lines.append(f"  {item.library}{hint}: {_files(item.files)}")
    if report.legacy_entries:
        lines.append("")
        lines.append("Legacy `app-template` entry found: run `modal-sandbox projects migrate-manifests`.")
    if report.unknown_entries:
        lines.append("")
        lines.append("Entries with ids missing from the registry: " + ", ".join(report.unknown_entries))
    lines.append("")
    lines.append("`styling`, `mobile` and `agent-skills` cannot be detected from code; the operator chooses them.")
    return "\n".join(lines)


def render_migration(report: MigrationReport, *, dry_run: bool) -> str:
    verb = "would migrate" if dry_run else "migrated"
    lines = []
    for outcome in report.outcomes:
        if outcome.status == "migrated":
            lines.append(f"{outcome.repo}: {verb} app-template into {', '.join(outcome.added) or 'no new entries'}")
        elif outcome.status == "unchanged":
            lines.append(f"{outcome.repo}: nothing to migrate")
        else:
            lines.append(f"{outcome.repo}: error: {outcome.message}")
    return "\n".join(lines) or "No connected projects found."
