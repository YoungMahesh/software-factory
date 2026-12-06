"""Device enrollment, explicit login actions, and generation-fenced reconciliation."""

from __future__ import annotations

import threading
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import uuid4

from . import _store
from ._models import DeviceRecord, DeviceState, now_iso, public_device

_locks_guard = threading.Lock()
_locks: dict[tuple[str, str], threading.RLock] = {}


class DeviceSignInError(RuntimeError):
    def __init__(self, message: str, status: int = 409, code: str | None = None,
                 approval_code: str | None = None, access_url: str | None = None):
        self.status = status
        self.code = code
        self.approval_code = approval_code
        self.access_url = access_url
        super().__init__(message)


def _lock(store, device_id="discovery"):
    key = (str(store.db_path.resolve()), device_id)
    with _locks_guard:
        return _locks.setdefault(key, threading.RLock())


def _client(client=None):
    if client is not None:
        return client
    # Transport is an independently integrated package; importing the API stays inert.
    from sandbox.t3_device_client import DeviceClient
    return DeviceClient()


def _account(store, protocol=None):
    from sandbox.t3_connect._worker import ConnectWorker
    owns_protocol = protocol is None
    if protocol is None:
        from sandbox.t3_connect._protocol import T3ConnectProtocol
        protocol = T3ConnectProtocol()
    worker = ConnectWorker(store, protocol, None)
    try:
        from sandbox.t3_connect._account_access import serialized
        from sandbox.t3_connect import _state
        with serialized(store):
            before = _state.read(store)
            token = worker._access_token()
            state = _state.read(store)
    finally:
        if owns_protocol:
            protocol.close()
    if (not token or not state.account_user_id or state.disconnect_pending or state.reauth_required
            or state.account_user_id != before.account_user_id):
        raise DeviceSignInError("Sign in to T3 Connect again before managing devices.", 409)
    return token, state.account_user_id


def _remote(client, token, row, operation, payload=None):
    try:
        return client.operate(token, row.environment_id, row.identity, row.session,
                              operation, payload)
    except Exception as exc:
        code = getattr(exc, "code", "")
        safe = {
            "approval_required": "Waiting for device approval in T3 Sharing & access.",
            "offline": "The device is offline. Bring it online and refresh.",
            "unauthorized": "T3 Connect authorization expired. Refresh to reconnect.",
            "unsupported": "This device does not support managed Codex sign-in.",
            "protocol": "T3 could not complete the device operation.",
        }.get(code, "T3 could not complete the device operation.")
        approval_code = getattr(exc, "approval_code", None)
        access_url = getattr(exc, "access_url", None)
        if not isinstance(approval_code, str) or not re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", approval_code):
            approval_code = None
        access_url = _safe_access_url(access_url)
        raise DeviceSignInError(safe, code=code if code in {"approval_required", "offline", "unauthorized", "unsupported", "protocol"} else "protocol",
                                approval_code=approval_code, access_url=access_url) from None


def _call_result(result: dict, operation: str) -> dict:
    if not isinstance(result, dict):
        raise DeviceSignInError("T3 returned an invalid device response.")
    return result


def _update(store, device_id, generation, mutate):
    saved = [False]
    snapshot = next((item for item in _store.read(store).devices if item.id == device_id), None)
    owner = snapshot.account_user_id if snapshot else None
    def change(state: DeviceState):
        row = next((item for item in state.devices if item.id == device_id), None)
        if row and row.generation == generation and row.status != "removed":
            mutate(row)
            row.updated_at = now_iso()
            saved[0] = True
        return state
    _store.modify(store, change, expected_account_id=owner)
    if not saved[0]:
        raise DeviceSignInError("This device changed while the operation was in progress. Refresh it.")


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


def _instance(item: dict) -> dict:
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


def list_devices(store) -> dict:
    return {"devices": [public_device(row) for row in _store.read(store).devices]}


def discover(store, client=None, protocol=None) -> dict:
    token, _ = _account(store, protocol)
    try:
        hosts = _client(client).discover(token)
    except Exception as exc:
        if getattr(exc, "code", None) == "unauthorized":
            raise DeviceSignInError("Sign in to T3 Connect again before discovering devices.", 409) from None
        raise DeviceSignInError("T3 could not discover linked devices.") from None
    return {"hosts": [{"environment_id": str(row.get("environment_id", row.get("environmentId", ""))),
                        "name": str(row.get("name") or row.get("environment_id") or row.get("environmentId") or "Device")}
                       for row in hosts if isinstance(row, dict)]}


def enroll(store, environment_id: str, client=None, protocol=None) -> dict:
    with _lock(store, "enroll:" + environment_id):
        token, account_id = _account(store, protocol)
        discovered = discover(store, client, protocol)["hosts"]
        host = next((item for item in discovered if item["environment_id"] == environment_id), None)
        if not host:
            raise DeviceSignInError("Select a device returned by T3 Connect discovery.", 400)
        existing = next((row for row in _store.read(store).devices if row.environment_id == environment_id and row.status != "removed"), None)
        if existing:
            return refresh(store, existing.id, client, protocol)
        transport = _client(client)
        try:
            identity = transport.new_identity()
        except Exception:
            raise DeviceSignInError("Could not create a private device management identity.") from None
        row = DeviceRecord(id=uuid4().hex, environment_id=environment_id, name=host["name"],
                           identity=identity, account_user_id=account_id)
        _store.modify(store, lambda state: (state.devices.append(row) or state), expected_account_id=account_id)
        return refresh(store, row.id, transport, protocol)


def _get(store, device_id, protocol=None):
    row = next((item for item in _store.read(store).devices if item.id == device_id), None)
    if not row:
        raise DeviceSignInError("Device Sign-in not found.", 404)
    return row


def _account_for_row(store, row, protocol=None):
    token, account_id = _account(store, protocol)
    if account_id != row.account_user_id:
        raise DeviceSignInError("This device belongs to a different T3 Connect account. Remove it and enroll again.")
    return token


def refresh(store, device_id: str, client=None, protocol=None) -> dict:
    with _lock(store, device_id):
        row = _get(store, device_id, protocol)
        if row.status == "removed":
            return public_device(row)
        token = _account_for_row(store, row, protocol)
        try:
            result = _call_result(_remote(_client(client), token, row, "inspect"), "inspect")
        except DeviceSignInError as exc:
            mapped = {"offline": "offline", "unauthorized": "reauth_required",
                      "unsupported": "unsupported", "approval_required": "waiting_for_approval"}.get(exc.code, "error")
            _update(store, row.id, row.generation, lambda current: _mark_remote_failure(current, mapped, str(exc)))
            if exc.code in {"offline", "approval_required"}:
                _update(store, row.id, row.generation, lambda current: _approval_metadata(current, exc))
                return public_device(_get(store, row.id, protocol))
            raise
        _update(store, row.id, row.generation, lambda current: _apply_inspect(current, result))
        latest = _get(store, row.id, protocol)
        if latest.attempt and latest.status != "waiting_for_approval":
            _reconcile_attempt(store, latest, token, _client(client))
        return public_device(_get(store, row.id, protocol))


def _reconcile_attempt(store, row, token, client):
    attempt = row.attempt
    if not attempt or not attempt.get("remote_flow_id"):
        return
    if attempt.get("phase") in {"succeeded", "failed", "cancelled", "expired"}:
        return
    if _is_expired(attempt.get("expires_at")):
        _update(store, row.id, row.generation, lambda current: _expire_attempt(current))
        return
    operation = "cancel" if attempt.get("phase") == "cancelling" else "poll"
    try:
        result = _remote(client, token, row, operation, {"flowId": attempt["remote_flow_id"],
                                                        "instanceId": attempt["instance_id"]})
    except DeviceSignInError as exc:
        if operation == "cancel" and exc.code in {"protocol", "unsupported"}:
            _update(store, row.id, row.generation, lambda current: _hold_uncertain_attempt(current, "interrupted"))
            return
        raise
    auth = result.get("auth", {})
    reported_flow = auth.get("flowId", auth.get("flow_id")) if isinstance(auth, dict) else None
    if reported_flow != attempt["remote_flow_id"]:
        _update(store, row.id, row.generation, lambda current: _hold_uncertain_attempt(current, "interrupted"))
    elif operation == "cancel":
        _apply_auth(store, row, {**auth, "phase": "cancelled"}, result.get("session"))
    else:
        _apply_auth(store, row, auth, result.get("session"))


def _apply_auth(store, row, auth, session=None):
    if not isinstance(auth, dict):
        return
    def update(current):
        if not current.attempt:
            return
        bound_flow = current.attempt.get("remote_flow_id")
        reported_flow = auth.get("flowId", auth.get("flow_id"))
        mismatch = reported_flow is not None and reported_flow != bound_flow
        phase = "interrupted" if mismatch else (auth.get("phase") or "interrupted")
        current.attempt["phase"] = phase
        current.attempt["error"] = "The device could not complete this authorization." if phase in {"failed", "interrupted", "expired"} else None
        # Only a currently bound flow can expose the URL. Never store submitted callback URLs.
        needs_url = phase in {"waiting", "starting", "verifying"}
        url = auth.get("authorizationUrl", auth.get("authorization_url"))
        current.attempt["authorization_url"] = url if needs_url and isinstance(url, str) and not mismatch else None
        current.attempt["expires_at"] = auth.get("expiresAt", auth.get("expires_at")) or current.attempt.get("expires_at")
        if isinstance(session, dict):
            current.session = session
        if phase == "succeeded":
            current.status = "ready"
        # Connection health is owned by inspect; OAuth phase never changes it.
    _update(store, row.id, row.generation, update)


def login(store, device_id: str, instance_id: str, replace=False, client=None, protocol=None) -> dict:
    with _lock(store, device_id):
        row = _get(store, device_id, protocol)
        if row.status != "ready":
            raise DeviceSignInError("Device must be online and ready before starting sign-in.")
        if row.attempt and row.attempt.get("phase") in {"starting", "waiting", "verifying", "cancelling"}:
            raise DeviceSignInError("A login attempt is already active. Refresh or cancel it before retrying.")
        token = _account_for_row(store, row, protocol)
        transport = _client(client)
        try:
            snapshot = _call_result(_remote(transport, token, row, "inspect"), "inspect")
        except DeviceSignInError as exc:
            mapped = {"offline": "offline", "unauthorized": "reauth_required",
                      "unsupported": "unsupported", "approval_required": "waiting_for_approval"}.get(exc.code, "error")
            _update(store, row.id, row.generation, lambda current: _mark_remote_failure(current, mapped, str(exc)))
            if exc.code == "approval_required":
                _update(store, row.id, row.generation, lambda current: _approval_metadata(current, exc))
            raise
        _update(store, row.id, row.generation, lambda current: _apply_inspect(current, snapshot))
        row = _get(store, device_id, protocol)
        if row.status != "ready":
            raise DeviceSignInError("Device must be online and ready before starting sign-in.")
        instance = next((item for item in row.instances if item["instance_id"] == instance_id), None)
        if not instance:
            raise DeviceSignInError("Select an instance reported by this device.", 400)
        if not instance["managed"]:
            raise DeviceSignInError("Manual Codex instances are unsupported login targets.", 400)
        if instance["signed_in"] and replace is not True:
            raise DeviceSignInError("This instance already has a working login. Confirm replacement first.", 409)
        attempt_id = uuid4().hex
        generation = row.generation + 1
        row.attempt = {"id": attempt_id, "instance_id": instance_id, "phase": "starting",
                       "authorization_url": None, "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(), "error": None,
                       "remote_flow_id": None}
        row.status = "ready"
        row.generation = generation
        _save_row(store, row, expected_generation=generation - 1)
        try:
            result = _remote(transport, token, row, "start", {"instanceId": instance_id})
        except DeviceSignInError:
            _update(store, row.id, generation, lambda current: _interrupt(current, "Login start could not be confirmed. Refresh before retrying."))
            raise
        auth = result.get("auth", {})
        flow = auth.get("flowId", auth.get("flow_id")) if isinstance(auth, dict) else None
        if not isinstance(flow, str) or not flow:
            _update(store, row.id, generation, lambda current: _interrupt(current, "Login start could not be confirmed. Refresh before retrying."))
            raise DeviceSignInError("Login start could not be confirmed. Refresh before retrying.")
        def apply(current):
            current.attempt["remote_flow_id"] = flow
            if isinstance(result.get("session"), dict):
                current.session = result["session"]
            current.status = "ready"
        _update(store, row.id, generation, apply)
        _apply_auth(store, row, auth, result.get("session"))
        return public_device(_get(store, row.id, protocol))


def _save_row(store, row, expected_generation=None):
    saved = [False]
    def save(state):
        old = next((item for item in state.devices if item.id == row.id), None)
        if old is None:
            raise DeviceSignInError("Device Sign-in not found.", 404)
        if old.status == "removed" or (expected_generation is not None and old.generation != expected_generation):
            return state
        state.devices[state.devices.index(old)] = row
        saved[0] = True
        return state
    _store.modify(store, save, expected_account_id=row.account_user_id)
    if not saved[0]:
        raise DeviceSignInError("This device changed while the operation was in progress. Refresh it.")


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
    if row.attempt and status in {"offline", "reauth_required", "error"} and row.attempt.get("phase") != "cancelling":
        row.attempt["phase"] = "interrupted"
        row.attempt["authorization_url"] = None


def _approval_metadata(row, exc):
    row.status = "waiting_for_approval" if exc.code == "approval_required" else "offline"
    row.approval_code = exc.approval_code
    row.access_url = exc.access_url


def _is_expired(value):
    try:
        deadline = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) >= deadline
    except (AttributeError, TypeError, ValueError):
        return False


def _expire_attempt(row):
    if row.attempt:
        row.attempt.update(phase="expired", authorization_url=None, error="This authorization attempt expired. Retry sign-in.")


def _cancel_pending(row):
    if row.attempt:
        row.attempt["phase"] = "cancelling"
        row.attempt["authorization_url"] = None


def complete(store, device_id, attempt_id, callback_url, client=None, protocol=None):
    return _attempt_action(store, device_id, attempt_id, "complete", {"callbackUrl": callback_url}, client, protocol)


def cancel(store, device_id, attempt_id, client=None, protocol=None):
    return _attempt_action(store, device_id, attempt_id, "cancel", None, client, protocol)


def _attempt_action(store, device_id, attempt_id, operation, payload, client, protocol):
    with _lock(store, device_id):
        row = _get(store, device_id, protocol)
        attempt = row.attempt
        if not attempt or attempt.get("id") != attempt_id or not attempt.get("remote_flow_id"):
            raise DeviceSignInError("This login attempt is no longer current.", 409)
        if _is_expired(attempt.get("expires_at")):
            _update(store, row.id, row.generation, _expire_attempt)
            raise DeviceSignInError("This login attempt expired. Retry sign-in.", 409)
        token = _account_for_row(store, row, protocol)
        data = dict(payload or {})
        data["flowId"] = attempt["remote_flow_id"]
        data["instanceId"] = attempt["instance_id"]
        generation = row.generation
        if operation == "cancel":
            _update(store, row.id, generation, _cancel_pending)
            row = _get(store, device_id, protocol)
        try:
            result = _remote(_client(client), token, row, operation, data)
        except DeviceSignInError:
            phase = "cancelling" if operation == "cancel" else "interrupted"
            _update(store, row.id, generation, lambda current: _hold_uncertain_attempt(current, phase))
            raise
        _update(store, row.id, generation, lambda current: setattr(current, "session", result["session"])
                if isinstance(result.get("session"), dict) else None)
        auth = result.get("auth", {})
        reported_flow = auth.get("flowId", auth.get("flow_id")) if isinstance(auth, dict) else None
        if reported_flow != attempt["remote_flow_id"]:
            _update(store, row.id, generation, lambda current: _hold_uncertain_attempt(current, "interrupted"))
        elif operation == "cancel":
            _apply_auth(store, row, {**auth, "phase": "cancelled"}, result.get("session"))
        else:
            _apply_auth(store, row, auth, result.get("session"))
        return public_device(_get(store, row.id, protocol))


def _hold_uncertain_attempt(row, phase):
    if row.attempt:
        row.attempt["phase"] = phase
        row.attempt["authorization_url"] = None


def sign_out(store, device_id, instance_id, confirmed, client=None, protocol=None):
    if confirmed is not True:
        raise DeviceSignInError("Confirm sign-out of this managed Codex instance.", 400)
    with _lock(store, device_id):
        row = _get(store, device_id, protocol)
        instance = next((item for item in row.instances if item["instance_id"] == instance_id), None)
        if not instance or not instance["managed"]:
            raise DeviceSignInError("Select a managed instance on this device.", 400)
        token = _account_for_row(store, row, protocol)
        result = _remote(_client(client), token, row, "logout", {"instanceId": instance_id})
        auth = result.get("auth", {})
        generation = row.generation
        def clear(current):
            for target in current.instances:
                if target["instance_id"] == instance_id:
                    target["signed_in"] = False
                    target["account"] = None
            current.attempt = None
            if isinstance(result.get("session"), dict):
                current.session = result["session"]
        _update(store, row.id, generation, clear)
        return public_device(_get(store, row.id, protocol))


def remove(store, device_id):
    result = [None]
    def erase(state):
        row = next((item for item in state.devices if item.id == device_id), None)
        if row is None:
            return state
        if row.status != "removed":
            row.generation += 1
            row.status = "removed"
            row.revocation_status = "unverified"
            row.error = "Factory access erased. Revoke this client in T3 Sharing & access if required."
            row.identity = {}
            row.session = None
            row.attempt = None
            row.approval_code = row.access_url = None
            row.updated_at = now_iso()
        result[0] = public_device(row)
        return state
    _store.modify(store, erase)
    if result[0] is None:
        raise DeviceSignInError("Device Sign-in not found.", 404)
    return result[0]
