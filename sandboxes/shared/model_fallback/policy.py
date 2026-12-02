"""Pure conversation eligibility and recovery decisions, shared by host and worker."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json


def timestamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def key(selection):
    return f"{selection.get('instanceId')}:{selection.get('model')}"


def normalized(selection):
    opts = selection.get("options") or {}
    if isinstance(opts, list):
        opts = {item["id"]: item["value"] for item in opts}
    return {"instanceId": selection.get("instanceId"), "model": selection.get("model"), "options": opts}


def eligible(thread):
    if any(thread.get(name) for name in ("archivedAt", "deletedAt", "pendingRuntimeRequest",
                                       "pendingGuestMessageCount", "blockedOnThreadWait", "pendingBackgroundTasks", "hasActionableProposedPlan")):
        return False
    if thread.get("settledOverride") == "settled" or (thread.get("settledAt") and thread.get("settledOverride") != "active"):
        return False
    if (thread.get("lineage") or {}).get("relationshipToParent") == "subagent":
        return False
    return thread.get("status") not in ("waiting", "cancelled", "interrupted")


def available(choice, providers):
    provider = next((p for p in providers if p["instance_id"] == choice["instance_id"]), None)
    if not provider or provider.get("provider") != choice["provider"]:
        return "Sign-in is not configured in this sandbox"
    if not provider.get("enabled") or not provider.get("installed") or not provider.get("ready"):
        return "Provider is disabled, unavailable, or needs sign-in"
    model = next((m for m in provider.get("models", []) if m.get("slug") == choice["model"]), None)
    if model is None:
        return "Model is not advertised by this sandbox"
    descriptors = {d["id"]: d for d in (model.get("capabilities") or {}).get("optionDescriptors", [])}
    for name, value in choice.get("options", {}).items():
        descriptor = descriptors.get(name)
        if not descriptor or value not in [o["id"] for o in descriptor.get("options", [])]:
            return f"Unsupported model option: {name}"
    return None


def quota_block(provider, now):
    """Stale observations are unknown; all applicable account windows must have room."""
    quota = provider.get("quota") or {}
    checked = timestamp(quota.get("checkedAt"))
    if checked is None or not 0 <= now - checked <= 300:
        return False, None
    windows = [w for w in quota.get("windows", []) if isinstance(w.get("usedPercent"), (int, float))
               and w["usedPercent"] >= 100 and (timestamp(w.get("resetsAt")) or now + 1) > now]
    if not windows:
        return False, None
    resets = [timestamp(w.get("resetsAt")) for w in windows]
    return True, max(resets) if all(t is not None for t in resets) else None


def event(state, status, reason, **details):
    state.update(status=status, reason=reason, **details)
    history = state.setdefault("history", [])
    if not history or (history[-1]["status"], history[-1]["reason"]) != (status, reason):
        history.append({"at": datetime.now(timezone.utc).isoformat(), "status": status, "reason": reason,
                        "model": state.get("current", {}).get("model")})
        del history[:-100]
    return state


def decide(state, thread, providers, now):
    """Mutate persisted bookkeeping and return one eligible selection, or None."""
    if not state.get("enabled"):
        return None
    if thread is None:
        state["enabled"] = False
        event(state, "paused", "Conversation no longer exists")
        return None
    if normalized(thread.get("modelSelection", {})) != normalized(state["current"]):
        state["enabled"] = False
        event(state, "paused", "Model changed manually; apply a fallback setting to enable again")
        return None
    if not eligible(thread) or thread.get("latestRunStopRequested"):
        event(state, "paused", "Conversation is stopped, settled, or waiting for input or other work")
        return None
    if thread.get("status") != "failed":
        event(state, "working" if thread.get("activeRunId") else "idle", "Following the enrolled conversation")
        return None
    if thread.get("lastErrorClass") != "usage_limit":
        state["enabled"] = False
        event(state, "paused", "Recovery paused after a non-quota error")
        return None
    run_id = thread.get("latestRunId")
    if not run_id:
        event(state, "paused", "Quota failure has no run identity")
        return None
    blocked = state.setdefault("blocked", {})
    if state.get("observed_run") != run_id:
        state["observed_run"] = run_id
        provider = next((p for p in providers if p["instance_id"] == state["current"]["instanceId"]), {})
        blocked[key(state["current"])] = {"reset": timestamp(thread.get("usageLimitResetAt")),
                                          "identity": provider.get("quota_identity")}
    candidates = [state["origin"], *state["sequence"]]
    current_index = next((i for i, c in enumerate(candidates) if key(c) == key(state["current"])), 0)
    waiting = []
    for selection in candidates[current_index + 1:] + candidates[:current_index + 1]:
        provider = next((p for p in providers if p["instance_id"] == selection["instanceId"]), None)
        choice = {"instance_id": selection["instanceId"], "model": selection["model"],
                  "provider": provider.get("provider") if provider else "", "options": selection.get("options", {})}
        reason = available(choice, providers)
        if reason:
            continue
        relevant = [v for k, v in blocked.items() if k == key(selection) or (
            v.get("identity") and v["identity"] == provider.get("quota_identity"))]
        unresolved = [v for v in relevant if v.get("reset") is None or v["reset"] > now]
        if unresolved:
            resets = [v.get("reset") for v in unresolved]
            if all(r is not None for r in resets):
                waiting.append(max(resets))
            continue
        exhausted, reset = quota_block(provider, now)
        if exhausted:
            if reset:
                waiting.append(reset)
            continue
        attempt = hashlib.sha256(json.dumps([state["generation"], run_id, key(selection)], sort_keys=True).encode()).hexdigest()
        if state.get("attempt_id") == attempt:
            event(state, "paused", "A previous continuation has an uncertain result; review before retrying")
            return None
        state["attempt_id"] = attempt
        state["target"] = selection
        event(state, "switching", f"Quota exhausted; continuing on {selection['model']}")
        return selection
    if waiting:
        event(state, "waiting_reset", "Configured choices exhausted; waiting for a provider reset", reset_at=min(waiting))
    else:
        event(state, "paused", "No usable fallback with a known reset; review sign-ins and choices")
    return None
