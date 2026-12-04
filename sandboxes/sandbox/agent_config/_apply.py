"""Apply a compiled Orchestration Spec to each running Development Sandbox."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import importlib.resources
import json
import logging
from typing import Any

from . import _compiler
from ._core import load_default

logger = logging.getLogger(__name__)
_TIMEOUT_SECS = 90


@dataclass(frozen=True)
class Effect:
    path: str
    effect: str


EFFECTS = (
    Effect(_compiler.CODEX_PATH, "new_session"),
    Effect(_compiler.CLAUDE_PATH, "new_session"),
    Effect(_compiler.CLAUDE_SETTINGS_PATH, "new_session"),
    Effect(_compiler.T3_DEFAULTS_PATH, "new_sandbox"),
    Effect(_compiler.OPENCODE_PATH, "new_session"),
)


def _validate_effects() -> None:
    paths = [effect.path for effect in EFFECTS]
    if len(paths) != len(set(paths)):
        raise ValueError("Orchestration Spec effect table contains duplicate paths")
    if any(effect.effect not in {"live", "new_session", "relaunch", "new_sandbox"} for effect in EFFECTS):
        raise ValueError("Orchestration Spec effect table contains an unknown effect")
    compiled = set(_compiler.compile_files(load_default()))
    if set(paths) != compiled:
        raise ValueError("Orchestration Spec effect table must cover every compiled path exactly once")


_validate_effects()


def _driver(files: dict[str, str]) -> str:
    """Check remote file contents, atomically install changes, then run the Writing Model patch."""
    from sandbox._sandbox_startup import INSTALL_DEFAULTS

    patch_source = importlib.resources.files("shared").joinpath("writing_model.py").read_text(encoding="utf-8")
    # INSTALL_DEFAULTS remains the one atomic writer. The driver passes only changed targets to it,
    # avoiding needless replacements while keeping the whole operation inside one sandbox.exec.
    return "\n".join((
        "import json, subprocess, sys",
        "from pathlib import Path",
        "files = json.loads(sys.argv[1])",
        "changed = {name: text for name, text in files.items() if not Path(name).is_file() or Path(name).read_text(encoding='utf-8') != text}",
        "if changed:",
        "    installed = subprocess.run(['python3', '-c', " + repr(INSTALL_DEFAULTS) + ", json.dumps(changed), 'true'], capture_output=True, text=True, timeout=60)",
        "    if installed.returncode:",
        "        print(json.dumps({'ok': False, 'applied': [], 'message': 'Compiled files could not be installed'})); sys.exit(0)",
        "patch = subprocess.run(['python3', '-c', " + repr(patch_source) + ", 'apply', sys.argv[2]], capture_output=True, text=True, timeout=60)",
        "try: result = json.loads(patch.stdout.strip().splitlines()[-1])",
        "except (ValueError, IndexError): result = {'ok': False, 'changed': False, 'message': 'The sandbox did not return a Writing Model result'}",
        "applied = list(changed)",
        "if result.get('changed'): applied.append('writing_model')",
        "result.update({'applied': applied})",
        "print(json.dumps(result))",
    ))


def _apply_one(info: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    identity = {"id": info["id"], "name": info.get("name") or info["id"], "profile": info.get("profile")}
    effects = {effect.path: effect.effect for effect in EFFECTS}
    try:
        from sandbox.lifecycle import lookup_sandbox

        sandbox, _, error = lookup_sandbox(info["id"], info.get("profile"))
        if sandbox is None:
            return {"sandbox": identity, "ok": False, "applied": [], "needs_new_session": [],
                    "needs_relaunch": [], "needs_new_sandbox": [], "message": error or "Sandbox not found",
                    "_unreachable": True}
        files = _compiler.compile_files(spec)
        entry = next(row for row in spec["models"]["writing"] if row["id"] == spec["writing_model"]["selected"])
        process = sandbox.exec(
            "python3", "-c", _driver(files), json.dumps(files), json.dumps(entry), timeout=_TIMEOUT_SECS,
        )
        output = process.stdout.read()
        code = process.wait()
        try:
            result = json.loads(output.strip().splitlines()[-1])
        except (ValueError, IndexError):
            result = {"ok": False, "applied": [], "message": "The sandbox did not return an apply result"}
        if code != 0:
            result.update(ok=False, message="The sandbox apply step failed")
        applied = result.get("applied", [])
        pending = {name: [path for path in applied if effects.get(path) == name]
                   for name in ("new_session", "relaunch", "new_sandbox")}
        return {
            "sandbox": identity,
            "ok": bool(result.get("ok")),
            "applied": applied,
            "needs_new_session": pending["new_session"],
            "needs_relaunch": pending["relaunch"],
            "needs_new_sandbox": pending["new_sandbox"],
            "message": result.get("message", ""),
            "_writing_model_changed": bool(result.get("changed")),
        }
    except Exception as exc:
        logger.warning("Orchestration Spec apply failed for %s: %s", info["id"], exc)
        return {"sandbox": identity, "ok": False, "applied": [], "needs_new_session": [],
                "needs_relaunch": [], "needs_new_sandbox": [],
                "message": f"Could not reach the sandbox ({type(exc).__name__})",
                "_writing_model_changed": False, "_unreachable": True}


def apply_to_running(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Apply once per running sandbox, isolating failures and bounding each sandbox exec."""
    from sandbox.lifecycle import get_sandboxes

    running = [row for row in get_sandboxes(app_name=None, all_apps=True, profile="all") if row.get("running")]
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(running)))) as pool:
        rows = list(pool.map(lambda info: _apply_one(info, spec), running))
    for row in rows:
        row.pop("_writing_model_changed", None)
        row.pop("_unreachable", None)
    return rows


def apply_writing_model_to_running(entry_id: str) -> list[dict[str, Any]]:
    """Legacy Writing Model response shape, backed by the generic apply operation."""
    from sandbox.apps._store import get_default_store

    spec = get_default_store().get_agent_config()[0]
    # Preserve the legacy endpoint's selected entry argument even if a caller races a save.
    spec = {**spec, "writing_model": {**spec["writing_model"], "selected": entry_id}}
    from sandbox.lifecycle import get_sandboxes

    running = [row for row in get_sandboxes(app_name=None, all_apps=True, profile="all") if row.get("running")]
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(running)))) as pool:
        applied = list(pool.map(lambda info: _apply_one(info, spec), running))
    legacy = []
    for row in applied:
        message = row["message"]
        if "does not exist yet" in message:
            status = "no_t3"
        elif not row["ok"]:
            status = "unreachable" if row.get("_unreachable") else "skipped"
        else:
            status = "applied" if row.get("_writing_model_changed") else "unchanged"
        sandbox = row["sandbox"]
        legacy.append({"sandbox_id": sandbox["id"], "name": sandbox["name"], "profile": sandbox["profile"],
                       "status": status, "message": message})
    return legacy
