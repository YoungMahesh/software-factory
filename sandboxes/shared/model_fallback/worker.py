"""Standalone, restartable recovery worker. It never invokes a model to monitor work."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

from .policy import decide, eligible, event, normalized
from .state import Store

ROOT = Path.home() / ".local/state/software-factory/model-fallback"


def bridge(request):
    process = subprocess.run(["node", str(Path(__file__).with_name("bridge.mjs"))],
                             input=json.dumps(request), text=True, capture_output=True, timeout=55)
    if process.returncode:
        raise RuntimeError("T3 rejected or did not confirm the recovery operation")
    return json.loads(process.stdout)


def command_id(attempt, action):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"factory-fallback:{attempt}:{action}"))


def tick(store, owner, rpc=bridge, now=None):
    now = time.time() if now is None else now
    states = [state for state in store.list(owner) if state.get("enabled")]
    if not states:
        return
    snapshot = rpc({"action": "inspect"})
    threads = {t["id"]: t for t in snapshot["threads"]}
    for state in states:
        generation = state["generation"]
        state["checked_at"] = now
        thread = threads.get(state["thread_id"])
        if state.get("expires_at") and now >= state["expires_at"]:
            state["enabled"] = False
            event(state, "paused", "Sandbox lifetime has ended; recovery stopped")
            store.save(owner, state, generation)
            continue
        # A crash after dispatch must not replay a possibly accepted command.
        if state.get("in_flight"):
            projection = rpc({"action": "projection", "thread_id": state["thread_id"]})
            accepted = next((run for run in projection.get("runs", []) if run.get("userMessageId") ==
                             command_id(state["attempt_id"], "message")), None)
            if accepted and normalized(accepted.get("modelSelection", {})) == normalized(state["target"]):
                state["current"] = state["target"]
                state.pop("in_flight", None)
                event(state, "working", f"Continued on {state['current']['model']}")
            else:
                state["enabled"] = False
                event(state, "paused", "Continuation result is uncertain; review and explicitly apply to resume")
            store.save(owner, state, generation)
            continue
        target = decide(state, thread, snapshot["providers"], now)
        if target is None:
            if state.get("expires_at") and state.get("reset_at", 0) >= state["expires_at"]:
                event(state, "paused", "Quota reset is beyond this sandbox's remaining lifetime")
            store.save(owner, state, generation)
            continue
        if state.get("expires_at") and state.get("reset_at", now) >= state["expires_at"]:
            event(state, "paused", "Quota reset is beyond this sandbox's remaining lifetime")
            store.save(owner, state, generation)
            continue
        # Claim the attempt durably before any command, fencing concurrent Apply requests.
        state["in_flight"] = True
        if not store.save(owner, state, generation):
            continue
        try:
            fresh = rpc({"action": "inspect"})
            latest = next((t for t in fresh["threads"] if t["id"] == state["thread_id"]), None)
            current = store.get(owner, state["thread_id"])
            if not current or current["generation"] != generation:
                continue
            if (
                not latest or not eligible(latest) or latest.get("latestRunStopRequested")
                or latest.get("status") != "failed" or latest.get("lastErrorClass") != "usage_limit"
                or latest.get("latestRunId") != state["observed_run"]
                or normalized(latest.get("modelSelection", {})) != normalized(state["current"])
                or latest.get("activeRunId")
            ):
                raise RuntimeError("Conversation changed before recovery")
            recovery = latest.get("limitRecovery")
            if recovery and recovery.get("autoResume"):
                rpc({"action": "dispatch", "command": {
                    "type": "thread.metadata.update", "threadId": state["thread_id"],
                    "commandId": command_id(state["attempt_id"], "cancel-reset"),
                    "limitRecovery": {"runId": state["observed_run"], "resetAt": latest["usageLimitResetAt"], "autoResume": False},
                }})
            # One continuation command carries both target selection and source-run identity.
            # T3 rejects stale source runs and pending user requests at dispatch time.
            result = rpc({"action": "dispatch", "command": {
                "type": "message.dispatch", "threadId": state["thread_id"],
                "commandId": command_id(state["attempt_id"], "continue"),
                "messageId": command_id(state["attempt_id"], "message"),
                "manualContinuationOfRunId": state["observed_run"],
                "modelSelection": target, "text": "", "attachments": [],
                "dispatchMode": {"type": "start_immediately"}, "createdBy": "agent", "creationSource": "server",
            }})
            if not isinstance(result, dict) or not isinstance(result.get("sequence"), int):
                raise RuntimeError("T3 did not confirm continuation")
            state["current"] = target
            state.pop("in_flight", None)
            state.pop("reset_at", None)
            event(state, "working", f"Continued on {target['model']}")
        except Exception:
            state["enabled"] = False
            event(state, "paused", "Recovery outcome is uncertain or the conversation changed; review before enabling")
        store.save(owner, state, generation)


def configure(store, owner, payload):
    thread_id = payload["thread_id"]
    old = store.get(owner, thread_id)
    state = {
        "thread_id": thread_id, "generation": str(uuid.uuid4()), "enabled": bool(payload["sequence"]),
        "origin": payload["origin"], "current": payload.get("current", payload["origin"]), "sequence": payload["sequence"],
        "expires_at": payload.get("expires_at"), "checked_at": time.time(), "history": (old or {}).get("history", []),
    }
    event(state, "idle" if state["enabled"] else "off", "Fallback enrollment applied" if state["enabled"] else "Automatic fallback off")
    store.save(owner, state)
    return state


def main():
    action, owner = sys.argv[1:3]
    if os.environ.get("MODAL_SANDBOX_ID") != owner:
        raise RuntimeError("Fallback enrollment belongs to a different sandbox; re-enroll explicitly")
    store = Store(ROOT / "state.sqlite")
    if action in ("configure", "status", "pause"):
        payload = json.load(sys.stdin)
        if action == "configure":
            result = configure(store, owner, payload)
        else:
            result = store.get(owner, payload["thread_id"])
            if action == "pause" and result:
                result.update(enabled=False, generation=str(uuid.uuid4()))
                event(result, "off", "Automatic fallback paused by operator")
                store.save(owner, result)
        print(json.dumps(result))
        return
    if action == "supervise":
        with (ROOT / "supervisor.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            while True:
                version = (ROOT / "runtime-version").read_text()
                process = subprocess.Popen([sys.executable, "-m", "model_fallback.worker", "serve", owner])
                while process.poll() is None:
                    time.sleep(1)
                    if (ROOT / "runtime-version").read_text() != version:
                        process.terminate()
                        process.wait(timeout=15)
                time.sleep(5)
    elif action == "serve":
        with (ROOT / "worker.lock").open("w") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            while True:
                try:
                    tick(store, owner)
                except Exception:
                    # T3 restarts/network outages do not spend quota or erase saved state.
                    pass
                time.sleep(15)
    else:
        raise ValueError("Unknown recovery operation")


if __name__ == "__main__":
    main()
