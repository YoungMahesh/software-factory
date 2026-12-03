"""Interpret a pinned T3 orchestration projection without guessing from error text."""

from dataclasses import dataclass
from typing import Any, Mapping

TERMINAL = frozenset({"completed", "failed", "cancelled", "interrupted", "rolled_back"})
ACTIVE = frozenset({"queued", "preparing", "starting", "running", "waiting"})


class RuntimeProtocolError(RuntimeError):
    """T3 returned a projection the worker cannot safely interpret."""


@dataclass(frozen=True)
class AttemptOutcome:
    run_id: str
    status: str
    failure_class: str | None
    failure_code: str | None
    needs_input: bool

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL

    @property
    def quota_exhausted(self) -> bool:
        return self.status == "failed" and self.failure_class == "usage_limit" and not self.needs_input


def inspect_attempt(projection: Mapping[str, Any], run_id: str) -> AttemptOutcome:
    """Read exactly one attempt from ``orchestration.getThreadProjection``.

    MCP thread-read and CLI thread-show omit the structured failure class. Their
    display text is insufficient to authorize fallback. Historical failures from
    other runs, including a prior exhausted attempt, never classify this run.
    """
    runs = projection.get("runs")
    items = projection.get("turnItems")
    requests = projection.get("runtimeRequests")
    if not all(isinstance(rows, list) for rows in (runs, items, requests)):
        raise RuntimeProtocolError("T3 orchestration projection is missing execution records")
    if any(not isinstance(row, dict) for rows in (runs, items, requests) for row in rows):
        raise RuntimeProtocolError("T3 orchestration projection contains invalid records")
    matches = [run for run in runs if run.get("id") == run_id]
    if len(matches) != 1:
        raise RuntimeProtocolError("T3 projection does not uniquely identify the requested run")
    status = matches[0].get("status")
    if not isinstance(status, str) or status not in TERMINAL | ACTIVE:
        raise RuntimeProtocolError("T3 returned an unsupported run status")
    errors = [item for item in items if item.get("runId") == run_id and item.get("type") == "error"]
    if any(type(item.get("ordinal")) is not int for item in errors):
        raise RuntimeProtocolError("T3 returned an invalid error ordering")
    failure = max(errors, key=lambda item: item.get("ordinal", 0)).get("failure") if errors else None
    if failure is not None and not isinstance(failure, dict):
        raise RuntimeProtocolError("T3 returned an invalid structured failure")
    failure = failure or {}
    failure_class, failure_code = failure.get("class"), failure.get("code")
    if any(value is not None and not isinstance(value, str) for value in (failure_class, failure_code)):
        raise RuntimeProtocolError("T3 returned invalid failure classification fields")
    needs_input = any(row.get("runId") == run_id and row.get("status") == "pending" for row in requests)
    return AttemptOutcome(run_id, status, failure_class, failure_code, needs_input)
