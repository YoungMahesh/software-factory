"""The Local Factory's tool report, for the Setup Checklist (ADR 0131, decision 4).

``pnpm run dev`` checks the machine's tools when it starts (``scripts/dev/doctor.mjs``) and saves the result as
``tools.json`` in the data directory. This module only reads that file back, so the check itself is not duplicated.
The report is a snapshot taken at startup. A Factory Host has no such file, and an unreadable or malformed one is
reported as unavailable rather than as an error, so the checklist shows no tool items instead of failing.
"""

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REPORT_FILENAME = "tools.json"
_TIERS = frozenset({"required", "provisioned", "detected"})
_STATUSES = frozenset({"ok", "warn", "missing", "unsupported"})
_MAX_TOOLS = 32
_MAX_TEXT = 400
_MAX_FILE_BYTES = 64 * 1024

UNAVAILABLE: dict[str, Any] = {"available": False, "generated_at": None, "tools": []}


def _text(value: Any) -> str | None:
    return value[:_MAX_TEXT] if isinstance(value, str) else None


def _tool(raw: Any) -> dict[str, str] | None:
    if not isinstance(raw, dict):
        return None
    name, detail = _text(raw.get("name")), _text(raw.get("detail"))
    if not name or detail is None or raw.get("tier") not in _TIERS or raw.get("status") not in _STATUSES:
        return None
    tool = {"name": name, "tier": raw["tier"], "status": raw["status"], "detail": detail}
    if hint := _text(raw.get("hint")):
        tool["hint"] = hint
    return tool


def read_tools_report(environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The saved report as ``{"available", "generated_at", "tools"}``; unavailable outside a Local Factory."""
    env = os.environ if environ is None else environ
    data_dir = (env.get("FACTORY_DATA_DIR") or "").strip()
    if env.get("FACTORY_LOCAL_FACTORY") != "1" or not data_dir:
        return dict(UNAVAILABLE)
    path = Path(data_dir) / REPORT_FILENAME
    try:
        if path.stat().st_size > _MAX_FILE_BYTES:
            return dict(UNAVAILABLE)
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(UNAVAILABLE)
    entries = raw.get("tools") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        return dict(UNAVAILABLE)
    tools = [tool for tool in map(_tool, entries[:_MAX_TOOLS]) if tool]
    return {"available": True, "generated_at": _text(raw.get("generated_at")), "tools": tools}
