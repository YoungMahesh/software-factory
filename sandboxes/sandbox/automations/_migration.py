"""Idempotent migration of task-backed repository settings and label batches."""

from __future__ import annotations

from ._models import Readiness, Task, now_iso


def migrate_legacy_workflows(connection) -> None:
    """Retire label-selected issue batches without deleting saved work or schedules.

    Repository settings remain hidden immutable revisions, never runnable tasks.
    Legacy label-based tasks keep their prompt, files and history, are paused, and
    direct the operator to the one Issues browser.
    """
    mapped = {row[0] for row in connection.execute(
        "SELECT task_id FROM automation_repository_settings").fetchall()}
    for task_id, revision, raw in connection.execute(
            "SELECT id,revision,data FROM automation_tasks").fetchall():
        task = Task.model_validate_json(raw)
        updates: dict = {}
        if task.issue_labels:
            updates.update(issue_labels=[], enabled=False, readiness=Readiness(
                ready=False,
                detail="The legacy issue-label batch workflow was retired. "
                       "Review and implement Issues from the Issues page.",
                checks=[],
            ))
        if task_id in mapped:
            updates.update(issue_labels=[], enabled=False, skill="", files={})
        if not updates:
            continue
        migrated = Task.model_validate(
            {**task.model_dump(), **updates, "updated_at": now_iso()})
        connection.execute(
            "UPDATE automation_tasks SET data=? WHERE id=? AND revision=?",
            (migrated.model_dump_json(), task_id, revision),
        )
