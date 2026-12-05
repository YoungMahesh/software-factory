"""Normalize the T3 shell projection into the Automation Run canvas.

The orchestrator is the run's own T3 thread. Delegated subagents are child
threads whose lineage names the orchestrator as parent. The shell snapshot is
metadata only; it is polled while the run is live and persisted with the run so
the dashboard can still show the tree after the container stops.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

_PHASES = {"discover", "implement", "verify"}
_TERMINAL = {"done", "blocked"}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _threads(shell: Any) -> list[dict[str, Any]]:
    if isinstance(shell, dict) and isinstance(shell.get("threads"), list):
        return [row for row in shell["threads"] if isinstance(row, dict)]
    snapshot = _mapping(shell).get("snapshot")
    if isinstance(snapshot, dict) and isinstance(snapshot.get("threads"), list):
        return [row for row in snapshot["threads"] if isinstance(row, dict)]
    return []


def _time(value: Any) -> datetime | None:
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _duration(start: Any, end: Any) -> str:
    began = _time(start)
    if began is None:
        return "—"
    stopped = _time(end) or datetime.now(timezone.utc)
    seconds = max(0, int((stopped - began).total_seconds()))
    if seconds < 60:
        return f"{seconds}s"
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m"


def _normal(value: Any) -> str:
    return "".join(char for char in _text(value).casefold() if char.isalnum())


def _provider_model(thread: dict[str, Any]) -> tuple[str, str]:
    selection = _mapping(thread.get("modelSelection"))
    instance = _text(thread.get("providerInstanceId")) or _text(
        selection.get("instanceId")
    )
    model = _text(selection.get("model")) or _text(selection.get("modelId"))
    provider = {
        "claudeagent": "claude",
        "claude": "claude",
        "codex": "codex",
        "antigravity": "antigravity",
    }.get(instance.casefold(), instance)
    return provider, model or instance


def _status(thread: dict[str, Any]) -> str:
    raw = _text(thread.get("status")).casefold()
    if raw == "completed":
        return "done"
    if raw in {"failed", "cancelled", "interrupted"}:
        return "blocked"
    if raw in {"running", "starting", "preparing", "queued"}:
        return "running"
    if raw == "idle":
        return "done" if thread.get("latestRunId") else "queued"
    if raw == "waiting":
        return "blocked" if thread.get("lastErrorClass") else "queued"
    return "queued"


def _json_objects(text: str) -> list[dict[str, Any]]:
    """Return top-level JSON objects in an assistant message, tolerating prose and fences."""
    decoder = json.JSONDecoder()
    found: list[dict[str, Any]] = []
    index = 0
    while index < len(text):
        start = text.find("{", index)
        if start < 0:
            break
        try:
            value, consumed = decoder.raw_decode(text[start:])
        except ValueError:
            index = start + 1
            continue
        if isinstance(value, dict):
            found.append(value)
        index = start + max(1, consumed)
    return found


def parse_plan(projection: dict[str, Any]) -> dict[str, Any] | None:
    """Find the orchestrator's first plan block in its assistant messages."""
    for item in projection.get("turnItems") or []:
        if not isinstance(item, dict) or item.get("type") != "assistant_message":
            continue
        text = item.get("text")
        if not isinstance(text, str):
            continue
        for value in _json_objects(text):
            rows = value.get("subtasks")
            if isinstance(rows, list) and rows:
                return value
    return None


def _plan_rows(plan: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(plan, dict) or not isinstance(plan.get("subtasks"), list):
        return []
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(plan["subtasks"]):
        if not isinstance(item, dict):
            continue
        title = _text(item.get("title"))
        if not title:
            continue
        phase = _text(item.get("phase")).casefold()
        depends = item.get("depends_on")
        rows.append(
            {
                "id": _text(item.get("id")) or f"plan-{index + 1}",
                "title": title,
                "title_norm": _normal(title),
                "phase": phase if phase in _PHASES else None,
                "role": _text(item.get("role")) or "Subagent",
                "depends_on": [
                    str(value) for value in depends if isinstance(value, (str, int))
                ]
                if isinstance(depends, list)
                else [],
                "summary": _text(item.get("summary")),
            }
        )
    return rows


def _is_child(thread: dict[str, Any], parent_id: str) -> bool:
    lineage = _mapping(thread.get("lineage"))
    return (
        _text(lineage.get("parentThreadId")) == parent_id
        and _text(lineage.get("relationshipToParent")) == "subagent"
    )


def _match(
    rows: list[dict[str, Any]], thread: dict[str, Any], index: int
) -> dict[str, Any] | None:
    title = _normal(thread.get("title"))
    if title:
        for row in rows:
            if title and (row["title_norm"] in title or title in row["title_norm"]):
                return row
    return rows[index] if 0 <= index < len(rows) else None


def _event(
    now: datetime, kind: str, actor: str, text: str, thread_id: str | None = None
) -> dict[str, Any]:
    return {
        "at": now.isoformat(),
        "kind": kind,
        "actor": actor,
        "text": text,
        "thread_id": thread_id,
    }


def _subtask(thread: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
    provider, model = _provider_model(thread)
    title = _text(thread.get("title")) or (row["title"] if row else "Subagent thread")
    summary = row["summary"] if row else ""
    if not summary:
        summary = (
            _text(thread.get("lastErrorClass"))
            or f"T3 subagent thread · {_text(thread.get('status')) or 'unknown'}"
        )
    return {
        "id": _text(thread.get("id")) or (row["id"] if row else title),
        "title": title,
        "status": _status(thread),
        "phase": row["phase"] if row else None,
        "role": row["role"] if row else "Subagent",
        "model": model or "T3 Code",
        "provider": provider,
        "thread_id": _text(thread.get("id")),
        "duration": _duration(thread.get("createdAt"), thread.get("updatedAt")),
        "depends_on": row["depends_on"] if row else [],
        "summary": summary,
    }


def _planned_subtask(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"plan-{row['id']}",
        "title": row["title"],
        "status": "queued",
        "phase": row["phase"],
        "role": row["role"],
        "model": "Pending delegation",
        "provider": "",
        "thread_id": "",
        "duration": "—",
        "depends_on": row["depends_on"],
        "summary": row["summary"]
        or "Planned by the orchestrator; no subagent has been delegated yet.",
    }


def build_snapshot(
    shell: Any,
    run: Any,
    thread_id: str,
    projection: dict[str, Any],
) -> dict[str, Any]:
    """Build the one normalized object the run canvas consumes."""
    threads = _threads(shell)
    by_id = {_text(row.get("id")): row for row in threads if _text(row.get("id"))}
    orchestrator = by_id.get(thread_id, {})
    plan = parse_plan(projection)
    rows = _plan_rows(plan)
    children = [
        row
        for row in threads
        if _text(row.get("id")) != thread_id and _is_child(row, thread_id)
    ]

    previous = _mapping(getattr(run, "orchestration", None))
    previous_subtasks = {
        _text(row.get("id")): row
        for row in previous.get("subtasks") or []
        if isinstance(row, dict) and _text(row.get("id"))
    }
    now = datetime.now(timezone.utc)
    events = [row for row in previous.get("events") or [] if isinstance(row, dict)][
        -80:
    ]
    if not previous.get("events"):
        events.append(
            _event(now, "spawn", "Orchestrator", "Orchestrator thread started.")
        )
    if rows and not previous.get("plan"):
        events.append(
            _event(
                now,
                "spawn",
                "Orchestrator",
                f"Published a plan with {len(rows)} subtasks.",
            )
        )

    subtasks: list[dict[str, Any]] = []
    matched: set[str] = set()
    for index, child in enumerate(children):
        row = _match(rows, child, index)
        if row:
            matched.add(row["id"])
        item = _subtask(child, row)
        subtasks.append(item)
        old = previous_subtasks.get(item["id"])
        if old is None:
            events.append(
                _event(
                    now,
                    "delegate",
                    "Orchestrator",
                    f"Delegated “{item['title']}” to {item['model']}.",
                    item["thread_id"],
                )
            )
        elif _text(old.get("status")) != item["status"]:
            kind = (
                "complete"
                if item["status"] == "done"
                else "decision"
                if item["status"] == "blocked"
                else "start"
            )
            events.append(
                _event(
                    now,
                    kind,
                    item["title"],
                    f"Subagent thread is {item['status']}.",
                    item["thread_id"],
                )
            )

    for row in rows:
        if row["id"] not in matched:
            subtasks.append(_planned_subtask(row))

    provider, model = _provider_model(orchestrator)
    return {
        "captured_at": now.isoformat(),
        "live": True,
        "orchestrator": {
            "thread_id": thread_id,
            "status": _text(orchestrator.get("status"))
            or _text(getattr(run, "status", ""))
            or "unknown",
            "model": model or "T3 Code",
            "provider": provider,
            "title": _text(orchestrator.get("title")),
        },
        "plan": plan,
        "subtasks": subtasks,
        "events": events[-80:],
    }


def capture_and_persist(
    executor: Any,
    container: Any,
    run: Any,
    thread_id: str,
    projection: dict[str, Any],
    fence: int,
) -> None:
    """Best-effort snapshot. A shell read failure must never fail the Automation Run."""
    try:
        shell = container.threads()
        current = executor.store.get_run(run.id) or run
        snapshot = build_snapshot(shell, current, thread_id, projection)
        executor._persist(current, fence, orchestration=snapshot)
    except Exception as exc:
        try:
            executor._log(
                run,
                fence,
                f"Orchestration snapshot unavailable: {type(exc).__name__}: {exc}",
            )
        except Exception:
            pass


def subagent_threads(container: Any, thread_id: str) -> list[dict[str, Any]]:
    """Read the shell and return direct delegated threads; a failed shell is not fatal."""
    try:
        threads = _threads(container.threads())
    except Exception:
        return []
    return [row for row in threads if _text(row.get("id")) != thread_id and _is_child(row, thread_id)]


def wait_for_subagents(container: Any, thread_id: str, *, remaining: Any, sleep: Any, check: Any) -> None:
    """Do not stop the runtime while a delegated child is still working."""
    while True:
        check()
        active = [row for row in subagent_threads(container, thread_id) if _status(row) in {"running", "queued"}]
        if not active:
            return
        if remaining() <= 1:
            return
        sleep(min(2, remaining()))


def continue_parent(container: Any, run: Any, thread_id: str, selection: dict[str, Any], index: int) -> tuple[dict[str, Any], str]:
    """Ask the orchestrator to collect its delegated results and emit the final decision."""
    from ._outcome import RuntimeProtocolError
    from ._state import request_id

    message_id = request_id(run.id, index, "orchestration-continuation")
    container.control(rpc="orchestration.dispatchCommand", payload={
        "type": "message.dispatch",
        "commandId": request_id(run.id, index, "orchestration-continue"),
        "threadId": thread_id,
        "messageId": message_id,
        "text": "All delegated subagents have settled. Continue with the next planned subtask if one remains; "
                "otherwise finish the plan. End with the required JSON decision object. Do not create a new plan.",
        "modelSelection": selection,
        "attachments": [],
        "createdBy": "user",
        "creationSource": "server",
        "dispatchMode": {"type": "start_immediately"},
    })
    projection = container.projection(thread_id)
    rows = [row for row in projection.get("runs", []) if row.get("userMessageId") == message_id]
    if len(rows) != 1 or not rows[0].get("id"):
        raise RuntimeProtocolError("T3 continuation did not produce a single run")
    return projection, rows[0]["id"]


def final_after_grace(container: Any, thread_id: str, t3_run: str, projection: dict[str, Any],
                      sleep: Any, attempts: int = 3) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read the final JSON after a short grace period; the last message can trail the run status."""
    from ._state import final_response

    final = final_response(projection, t3_run)
    for _ in range(attempts):
        if final:
            return projection, final
        sleep(1)
        try:
            projection = container.projection(thread_id)
        except Exception:
            return projection, {}
        final = final_response(projection, t3_run)
    return projection, final


def handle_terminal(executor: Any, container: Any, run: Any, thread_id: str, t3_run: str,
                    projection: dict[str, Any], outcome: Any, fence: int, selection: Any,
                    continuations: int) -> tuple[dict[str, Any], str, bool]:
    """Wait for delegated children and give the orchestrator one turn to finish.

    A completed parent turn is not the end of the work when it has live child
    threads. T3 starts those children asynchronously; stopping the container at
    the parent's completion kills them before their result reaches the parent.
    """
    from ._outcome import inspect_attempt

    if outcome.needs_input or outcome.status != "completed":
        return projection, t3_run, False
    if not subagent_threads(container, thread_id):
        return projection, t3_run, False
    wait_for_subagents(
        container, thread_id,
        remaining=lambda: executor._remaining(run),
        sleep=executor.sleep,
        check=lambda: executor._check(run, fence),
    )
    projection = container.projection(thread_id)
    outcome = inspect_attempt(projection, t3_run)
    projection, final = final_after_grace(container, thread_id, t3_run, projection, executor.sleep)
    if outcome.needs_input or final:
        return projection, t3_run, False
    if continuations >= 8 or selection is None:
        return projection, t3_run, False
    projection, t3_run = continue_parent(container, run, thread_id, selection, continuations + 1)
    try:
        executor._save_meta(container, {"active_run_id": t3_run})
    except Exception:
        pass
    return projection, t3_run, True
