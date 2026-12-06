"""Device enrollment, explicit login actions, and generation-fenced reconciliation."""

from __future__ import annotations

import re
import threading
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from . import _store
from ._models import DeviceRecord, DeviceState, now_iso, public_device
from ._state_machine import (
    TERMINAL,
    _apply_inspect,
    _approval_metadata,
    _cancel_pending,
    _expire_attempt,
    _hold_uncertain_attempt,
    _interrupt,
    _is_expired,
    _mark_remote_failure,
    _safe_access_url,
    apply_auth,
)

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
        from sandbox.t3_connect import _state
        from sandbox.t3_connect._account_access import serialized
        with serialized(store):
            before = _state.read(store)
            token = worker._access_token()
            state = _state.read(store)
    finally:
        if owns_protocol:
            protocol.close()
    if (not token or not state.account_user_id or state.disconnect_pending or state.reauth_required
            or state.account_user_id != before.account_user_id):
        raise DeviceSignInError("Sign in to T3 Connect again before managing devices.", 409, "unauthorized")
    return token, state.account_user_id


def _remote(client, token, row, operation, payload=None):
    try:
        return client.operate(token, row.environment_id, row.identity, row.session,
                              operation, payload)
    except Exception as exc:  # noqa: BLE001 - sanitize untrusted transport failures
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


def list_devices(store) -> dict:
    return {"devices": [public_device(row) for row in _store.read(store).devices]}


def discover(store, client=None, protocol=None) -> dict:
    token, _ = _account(store, protocol)
    try:
        hosts = _client(client).discover(token)
    except Exception as exc:  # noqa: BLE001 - sanitize untrusted transport failures
        if getattr(exc, "code", None) == "unauthorized":
            raise DeviceSignInError("Sign in to T3 Connect again before discovering devices.", 409) from None
        raise DeviceSignInError("T3 could not discover linked devices.") from None
    return {"hosts": [{"environment_id": str(row.get("environment_id", row.get("environmentId", ""))),
                        "name": str(row.get("name") or row.get("environment_id") or row.get("environmentId") or "Device")}
                       for row in hosts if isinstance(row, dict)]}


def enroll(store, environment_id: str, client=None, protocol=None) -> dict:
    with _lock(store, "enroll:" + environment_id):
        _token, account_id = _account(store, protocol)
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
        except Exception:  # noqa: BLE001 - no transport details escape this boundary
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
        raise DeviceSignInError("This device belongs to a different T3 Connect account. Remove it and enroll again.", code="unauthorized")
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
            _update(store, row.id, row.generation, lambda current, error=exc: _mark_remote_failure(current, mapped, str(error)))
            if exc.code in {"offline", "approval_required"}:
                _update(store, row.id, row.generation, lambda current, error=exc: _approval_metadata(current, error))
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
    if attempt.get("phase") in TERMINAL and not attempt.get("cancel_requested"):
        return
    if _is_expired(attempt.get("expires_at")):
        _update(store, row.id, row.generation, _expire_attempt)
        row = _get(store, row.id)
        attempt = row.attempt
    operation = "cancel" if attempt.get("cancel_requested") or attempt.get("phase") == "cancelling" else "poll"
    try:
        result = _remote(client, token, row, operation, {"flowId": attempt["remote_flow_id"],
                                                        "instanceId": attempt["instance_id"]})
    except DeviceSignInError as exc:
        if operation != "cancel" or exc.code not in {"protocol", "unsupported"}:
            raise
        # T3 rejects cancel once a flow has completed or disappeared. A read is
        # safe after this ambiguous write and preserves the actual final outcome.
        result = _remote(client, token, row, "poll", {"flowId": attempt["remote_flow_id"],
                                                      "instanceId": attempt["instance_id"]})
    auth = result.get("auth", {})
    _apply_auth(store, row, auth, result.get("session"))


def _apply_auth(store, row, auth, session=None):
    _update(store, row.id, row.generation, lambda current: apply_auth(current, auth, session))


def login(store, device_id: str, instance_id: str, replace=False, client=None, protocol=None) -> dict:
    with _lock(store, device_id):
        row = _get(store, device_id, protocol)
        if row.status != "ready":
            raise DeviceSignInError("Device must be online and ready before starting sign-in.")
        if row.attempt and (row.attempt.get("cancel_requested") or row.attempt.get("phase") in {"starting", "waiting", "verifying", "cancelling"}):
            raise DeviceSignInError("A login attempt is already active. Refresh or cancel it before retrying.")
        token = _account_for_row(store, row, protocol)
        transport = _client(client)
        try:
            snapshot = _call_result(_remote(transport, token, row, "inspect"), "inspect")
        except DeviceSignInError as exc:
            mapped = {"offline": "offline", "unauthorized": "reauth_required",
                      "unsupported": "unsupported", "approval_required": "waiting_for_approval"}.get(exc.code, "error")
            _update(store, row.id, row.generation, lambda current, error=exc: _mark_remote_failure(current, mapped, str(error)))
            if exc.code == "approval_required":
                _update(store, row.id, row.generation, lambda current, error=exc: _approval_metadata(current, error))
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
                       "authorization_url": None, "expires_at": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(), "error": None,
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
        if operation != "cancel" and _is_expired(attempt.get("expires_at")):
            _update(store, row.id, row.generation, _expire_attempt)
            raise DeviceSignInError("This login attempt expired. Retry sign-in.", 409)
        token = _account_for_row(store, row, protocol)
        data = dict(payload or {})
        data["flowId"] = attempt["remote_flow_id"]
        data["instanceId"] = attempt["instance_id"]
        generation = row.generation
        if operation == "cancel":
            _update(store, row.id, generation, lambda current: (
                _cancel_pending(current), current.attempt.update(cancel_requested="operator")))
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
        _apply_auth(store, row, auth, result.get("session"))
        return public_device(_get(store, row.id, protocol))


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
        auth = result.get("auth")
        if not isinstance(auth, dict) or auth.get("instanceId", auth.get("instance_id")) != instance_id or auth.get("phase") != "idle":
            raise DeviceSignInError("The device could not confirm sign-out. Refresh its status before retrying.")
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
