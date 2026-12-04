"""Apply the Writing Model to sandboxes: at launch, and to every running sandbox on demand."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from importlib.resources import files
import json
import logging
import os
import time
from typing import Any, Callable, Mapping

import modal
from sandbox.agent_config._core import load_default, parse_yaml, validate_document

logger = logging.getLogger(__name__)
_EXEC_TIMEOUT_SECS = 60


def _source() -> str:
    return files("shared").joinpath("writing_model.py").read_text(encoding="utf-8")


def apply_to_sandbox(sandbox: Any, entry: Mapping[str, Any], *, wait_secs: float = 0) -> dict[str, Any]:
    """Run the shared patch step inside a sandbox; T3's settings watcher reloads the file."""
    deadline = time.monotonic() + wait_secs
    while True:
        proc = sandbox.exec("python3", "-c", _source(), "apply", json.dumps(dict(entry)), timeout=_EXEC_TIMEOUT_SECS)
        output = proc.stdout.read()
        proc.wait()
        try:
            result = json.loads(output.strip().splitlines()[-1])
        except (ValueError, IndexError):
            result = {"ok": False, "changed": False, "message": "The sandbox did not return a result"}
        if result.get("ok") or "does not exist yet" not in result.get("message", "") or time.monotonic() >= deadline:
            return result
        time.sleep(2)


def _effective_document(config: Mapping[str, str]) -> tuple[dict[str, Any], str | None]:
    """Read the effective document from the backend, falling back to the Built-in Default."""
    values = {**os.environ, **config}
    if values.get("FACTORY_BACKEND_LOCAL") == "1":
        from sandbox.apps._store import get_default_store
        return get_default_store().get_agent_config()[0], None
    try:
        local = modal.is_local()
    except AssertionError:
        local = True
    if not local:
        from sandbox.apps._store import get_default_store
        return get_default_store().get_agent_config()[0], None
    try:
        endpoint, user, password = (values.get("MODAL_SANDBOX_ENDPOINT_URL", "").rstrip("/"),
                                    values.get("WEB_UI_USERNAME"), values.get("WEB_UI_PASSWORD"))
        if not (endpoint and user and password):
            raise RuntimeError("Factory Backend credentials are not configured")
        import httpx
        response = httpx.get(endpoint + "/api/agent-config", auth=(user, password), timeout=15)
        response.raise_for_status()
        return validate_document(parse_yaml(response.json()["yaml"])), None
    except Exception as exc:
        return load_default(), f"Factory Backend Orchestration Spec unavailable ({type(exc).__name__}); using the Built-in Default"


def resolve_launch_entry(config: Mapping[str, str]) -> tuple[str, str | None]:
    """The saved Writing Model for a launch, or the Built-in Default with a log line."""
    document, note = _effective_document(config)
    selected = document["writing_model"]["selected"]
    if any(row["id"] == selected for row in document["models"]["writing"]):
        return selected, note
    default = load_default()
    return default["writing_model"]["selected"], "Factory Backend Orchestration Spec has an unknown Writing Model; using the Built-in Default"


def apply_on_launch(sandbox: Any, config: Mapping[str, str], log: Callable[[str], None]) -> None:
    """Best-effort, after T3 is ready: failure never fails a launch."""
    try:
        entry_id, note = resolve_launch_entry(config)
        if note:
            log(f"ℹ️ {note}")
        document, _ = _effective_document(config)
        entry = next(row for row in document["models"]["writing"] if row["id"] == entry_id)
        result = apply_to_sandbox(sandbox, entry, wait_secs=30)
        log(f"✍️ {result.get('message', 'Writing Model not applied')}")
    except Exception as exc:
        log(f"⚠️ Writing Model was not applied: {type(exc).__name__}")


def _apply_one(info: dict[str, Any], entry_id: str) -> dict[str, Any]:
    row = {"sandbox_id": info["id"], "name": info.get("name") or info["id"], "profile": info.get("profile")}
    try:
        from sandbox.lifecycle import lookup_sandbox
        sandbox, _, error = lookup_sandbox(info["id"], info.get("profile"))
        if sandbox is None:
            return {**row, "status": "unreachable", "message": error or "Sandbox not found"}
        from sandbox.apps._store import get_default_store
        document = get_default_store().get_agent_config()[0]
        entry = next(row for row in document["models"]["writing"] if row["id"] == entry_id)
        result = apply_to_sandbox(sandbox, entry)
    except Exception as exc:
        logger.warning("Writing Model apply failed for %s: %s", info["id"], exc)
        return {**row, "status": "unreachable", "message": f"Could not reach the sandbox ({type(exc).__name__})"}
    message = result.get("message", "")
    if "does not exist yet" in message:
        status = "no_t3"
    elif not result.get("ok"):
        status = "skipped"
    else:
        status = "applied" if result.get("changed") else "unchanged"
    return {**row, "status": status, "message": message}


def apply_to_running(entry_id: str) -> list[dict[str, Any]]:
    """Best-effort patch of every running sandbox, with one result row per sandbox."""
    from sandbox.lifecycle import get_sandboxes

    running = [s for s in get_sandboxes(app_name=None, all_apps=True, profile="all") if s.get("running")]
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(running)))) as pool:
        return list(pool.map(lambda info: _apply_one(info, entry_id), running))
