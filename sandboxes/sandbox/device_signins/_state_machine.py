"""Bound authorization outcomes and sanitized device status transitions."""

import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from ._models import DeviceRecord

ACTIVE = {"starting", "waiting", "verifying", "cancelling", "interrupted"}
TERMINAL = {"succeeded", "failed", "cancelled", "expired"}

def _apply_inspect(row: DeviceRecord, result: dict) -> None:
    rows = result.get("instances", [])
    row.instances = [parsed for item in rows if isinstance(item, dict)
                     if (parsed := _instance(item)) is not None]
    approval = result.get("approval")
    if isinstance(approval, dict):
        row.status = "waiting_for_approval"
        code = approval.get("code")
        row.approval_code = code if isinstance(code, str) and re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", code) else None
        row.access_url = _safe_access_url(approval.get("url"))
        row.error = "Waiting for device approval in T3 Sharing & access."
    else:
        row.approval_code = row.access_url = None
        row.error = None
        row.status = "ready" if any(item.get("managed") for item in row.instances) else "unsupported"
    if isinstance(result.get("session"), dict):
        row.session = result["session"]


def _instance(item: dict) -> dict | None:
    # Allowlist remote fields and recognize native camelCase response keys.
    ident = item.get("instance_id", item.get("instanceId"))
    if not isinstance(ident, str) or not ident:
        return None
    return {
        "instance_id": ident,
        "name": item.get("name") if isinstance(item.get("name"), str) else ident,
        "managed": item.get("managed") is True,
        "signed_in": item.get("signed_in", item.get("signedIn")) is True,
        "account": item.get("account") if isinstance(item.get("account"), str) else None,
    }


def _safe_access_url(value):
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
        return value if parts.scheme == "https" and parts.hostname and not parts.username and not parts.password and not parts.fragment else None
    except ValueError:
        return None


def _interrupt(row, message):
    if row.attempt:
        if row.attempt.get("phase") != "cancelling":
            row.attempt["phase"] = "interrupted"
            row.attempt["authorization_url"] = None
        row.attempt["error"] = message


def _mark_remote_failure(row, status, message):
    row.status = status
    row.error = message
    if status == "waiting_for_approval":
        row.approval_code = None
    if row.attempt and status in {"offline", "reauth_required", "error"} and row.attempt.get("phase") in ACTIVE - {"cancelling"}:
        row.attempt["phase"] = "interrupted"
        row.attempt["authorization_url"] = None


def _approval_metadata(row, exc):
    row.status = "waiting_for_approval" if exc.code == "approval_required" else "offline"
    row.approval_code = exc.approval_code
    row.access_url = exc.access_url


def _is_expired(value):
    try:
        deadline = datetime.fromisoformat(value)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=UTC)
        return datetime.now(UTC) >= deadline
    except (AttributeError, TypeError, ValueError):
        return False


def _expire_attempt(row):
    if row.attempt:
        row.attempt.update(phase="expired", authorization_url=None, cancel_requested="expiry",
                           error="This authorization attempt expired. Waiting for device cleanup.")


def _cancel_pending(row):
    if row.attempt:
        row.attempt["phase"] = "cancelling"
        row.attempt["authorization_url"] = None


def _hold_uncertain_attempt(row, phase):
    if row.attempt:
        row.attempt["phase"] = phase
        row.attempt["authorization_url"] = None



def apply_auth(row, auth, session=None):
    """Accept only the bound instance/flow; cancellation cannot rewrite success."""
    attempt = row.attempt
    if not attempt:
        return
    auth = auth if isinstance(auth, dict) else {}
    flow = auth.get("flowId", auth.get("flow_id"))
    instance = auth.get("instanceId", auth.get("instance_id"))
    phase = auth.get("phase")
    bound = (flow == attempt.get("remote_flow_id") and bool(flow)
             and instance == attempt.get("instance_id") and phase in ACTIVE | TERMINAL)
    requested = attempt.get("cancel_requested")
    gone = instance == attempt.get("instance_id") and phase == "idle" and flow is None
    if not bound:
        phase = "expired" if gone and requested == "expiry" else "interrupted"
    elif phase == "cancelled" and requested == "expiry":
        phase = "expired"
    attempt["phase"] = phase
    attempt["error"] = {
        "failed": "The device could not complete this authorization.",
        "interrupted": "The device no longer reports this authorization. Refresh before retrying.",
        "expired": "This authorization attempt expired. Retry sign-in.",
    }.get(phase)
    if phase == "succeeded" and requested:
        attempt["error"] = "Sign-in completed before cancellation. Use Sign out of Codex if needed."
    if (bound and phase in TERMINAL) or gone:
        attempt.pop("cancel_requested", None)
    url = auth.get("authorizationUrl", auth.get("authorization_url"))
    attempt["authorization_url"] = (url if bound and not requested and phase in {"starting", "waiting", "verifying"}
                                    and isinstance(url, str) else None)
    # The device may shorten the local ten-minute ceiling, never extend it.
    remote_expiry = auth.get("expiresAt", auth.get("expires_at"))
    try:
        remote = datetime.fromisoformat(remote_expiry)
        local = datetime.fromisoformat(attempt["expires_at"])
        if remote.tzinfo and local.tzinfo and remote < local:
            attempt["expires_at"] = remote.isoformat()
    except (AttributeError, KeyError, TypeError, ValueError):
        pass
    if isinstance(session, dict):
        row.session = session
