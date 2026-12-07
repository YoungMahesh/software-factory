"""Account-wide host inventory and explicit device removal."""
from __future__ import annotations

import time

from . import _state
from ._account_access import serialized
from ._models import now_iso
from ._protocol import T3ConnectProtocol
from ._service import public_view

DEFAULT_MANAGED_TUNNEL_LIMIT = 3
T3CHAT_PLAN_TUNNEL_LIMITS = {"pro": 10, "premier": 100}
NOTE = (
    "Registered hosts can differ from active tunnel allocations after tunnel release "
    "or teardown; occupied tunnel slots are reported as unknown."
)


class DeviceAccessError(RuntimeError):
    def __init__(self, message: str, status: int):
        self.status = status
        super().__init__(message)


def _reauth(state, user, refresh):
    if state.account_user_id == user and state.refresh_token == refresh:
        state.reauth_required = True
    return state


def _backoff(state, user, refresh, now):
    if state.account_user_id == user and state.refresh_token == refresh:
        state.refresh_failures += 1
        state.token_retry_at = now + min(300, 2 ** state.refresh_failures)
    return state


def _token(store, protocol, clock):
    with serialized(store):
        state = _state.read(store)
        if not state.account_user_id:
            raise DeviceAccessError("Sign in to T3 Connect before managing devices.", 409)
        if state.reauth_required:
            raise DeviceAccessError("Re-login to T3 Connect before managing devices.", 409)
        if state.access_token and state.token_expires_at > clock() + 60:
            return state.access_token, state.account_user_id
        if not state.refresh_token:
            _state.modify(store, lambda current: _reauth(current, state.account_user_id, state.refresh_token))
            raise DeviceAccessError("Re-login to T3 Connect before managing devices.", 409)
        try:
            refreshed = protocol.refresh_token(state.refresh_token)
        except Exception as exc:
            if getattr(getattr(exc, "category", None), "value", None) == "auth":
                _state.modify(store, lambda current: _reauth(current, state.account_user_id, state.refresh_token))
                raise DeviceAccessError("Re-login to T3 Connect before managing devices.", 409) from None
            _state.modify(store, lambda current: _backoff(current, state.account_user_id, state.refresh_token, clock()))
            raise DeviceAccessError("T3 Connect is temporarily unavailable. Retry.", 503) from None

        def save(current):
            if current.account_user_id == state.account_user_id and current.refresh_token == state.refresh_token:
                current.access_token = refreshed.access_token
                current.refresh_token = refreshed.refresh_token or state.refresh_token
                current.token_expires_at = clock() + refreshed.expires_in
                current.refresh_failures = current.token_retry_at = 0
            return current

        _state.modify(store, save)
        return refreshed.access_token, state.account_user_id


def _auth_fence(store, user, token):
    def mark(state):
        if state.account_user_id == user and state.access_token == token:
            state.reauth_required = True
        return state
    _state.modify(store, mark)


def _save_link(store, sandbox_id, generation, mutate) -> bool:
    saved = [False]

    def update(state):
        row = next((item for item in state.links if item.sandbox_id == sandbox_id), None)
        if row is None or row.generation != generation:
            return state
        mutate(row)
        saved[0] = True
        return state

    _state.modify(store, update)
    return saved[0]


def _inventory(store, protocol, token, user):
    try:
        rows = protocol.list_links(token)
    except Exception as exc:
        if getattr(getattr(exc, "category", None), "value", None) == "auth":
            _auth_fence(store, user, token)
        raise
    limit_known, max_slots, plan = False, None, None
    try:
        body = protocol.get_t3chat_link(token)
        override = body.get("maxTunnelsOverride")
        if override is not None:
            max_slots, plan = int(override), "override"
        elif body["available"] and isinstance(body.get("link"), dict) and body["link"].get("plan") in T3CHAT_PLAN_TUNNEL_LIMITS:
            plan = body["link"]["plan"]
            max_slots = T3CHAT_PLAN_TUNNEL_LIMITS[plan]
        else:
            plan, max_slots = "free", DEFAULT_MANAGED_TUNNEL_LIMIT
        limit_known = True
    except Exception as exc:
        if getattr(getattr(exc, "category", None), "value", None) == "auth":
            _auth_fence(store, user, token)
            raise
    state = _state.read(store)
    managed = {
        value: link for link in state.links if link.status != "unlinked"
        for value in (link.remote_id, link.environment_id) if value
    }
    devices = []
    for row in rows:
        environment_id = row.get("environmentId")
        if not isinstance(environment_id, str) or not environment_id:
            continue
        link = managed.get(environment_id)
        endpoint = row.get("endpoint") if isinstance(row.get("endpoint"), dict) else {}
        linked_at = row.get("linkedAt")
        devices.append({
            "environment_id": environment_id,
            "name": str(row.get("label") or "").strip() or environment_id,
            "linked_at": linked_at if isinstance(linked_at, str) and linked_at else None,
            "endpoint_kind": endpoint.get("providerKind") if isinstance(endpoint.get("providerKind"), str) and endpoint.get("providerKind") else None,
            "source": "factory_sandbox" if link else "external_host",
            "sandbox_id": link.sandbox_id if link else None,
            "profile": link.profile if link else None,
            "link_status": link.status if link else None,
        })
    devices.sort(key=lambda item: (item["linked_at"] is not None, item["linked_at"] or "", item["name"].lower(), item["environment_id"]), reverse=True)
    return {
        "devices": devices,
        "capacity": {"registered_count": len(devices), "occupied_slots": None, "max_slots": max_slots,
                     "plan": plan, "usage_known": False, "limit_known": limit_known, "note": NOTE},
        "fetched_at": now_iso(),
    }


def list_devices(store, *, protocol=None, clock=time.time):
    owns_protocol = protocol is None
    protocol = protocol or T3ConnectProtocol()
    try:
        token, user = _token(store, protocol, clock)
        try:
            return _inventory(store, protocol, token, user)
        except Exception as exc:
            if getattr(getattr(exc, "category", None), "value", None) == "auth":
                _auth_fence(store, user, token)
                raise DeviceAccessError("Re-login to T3 Connect before managing devices.", 409) from None
            raise DeviceAccessError("Could not load T3 Connect devices. Refresh to retry.", 502) from None
    finally:
        if owns_protocol:
            protocol.close()


def _finish_link_cleanup(row):
    row.remote_id = None
    row.remote_revoked = False
    row.creation_started = False
    row.environment_id = None
    row.next_retry_at = 0
    row.cleanup_attempts = 0
    row.status = "unlinked"
    row.error = row.error_code = None
    row.updated_at = now_iso()


def remove_device(store, environment_id: str, *, protocol=None, adapter=None, clock=time.time):
    environment_id = environment_id.strip()
    if not environment_id:
        raise ValueError("Environment ID is required.")
    owns_protocol = protocol is None
    protocol = protocol or T3ConnectProtocol()
    try:
        token, user = _token(store, protocol, clock)
        found = []

        def mark_unlinking(state):
            row = next((item for item in state.links if item.status != "unlinked" and environment_id in (item.remote_id, item.environment_id)), None)
            if row:
                row.desired = False
                row.status = "unlinking"
                row.error = row.error_code = None
                row.retries = row.next_retry_at = 0
                row.generation += 1
                row.updated_at = now_iso()
                found.append((row.sandbox_id, row.profile, row.generation))
            return state

        _state.modify(store, mark_unlinking)
        try:
            protocol.delete_link(token, environment_id)
        except Exception as exc:
            category = getattr(getattr(exc, "category", None), "value", "transient")
            if category == "auth":
                _auth_fence(store, user, token)
            if found:
                sandbox_id, _, generation = found[0]
                def record_error(row):
                    row.desired = False
                    row.status = "unlinking"
                    row.error_code = category if category in {"auth", "transient", "fatal"} else "transient"
                    row.error = "Account authorization is required." if category == "auth" else "Could not remove device from T3 Connect."
                    row.updated_at = now_iso()
                _save_link(store, sandbox_id, generation, record_error)
            message = "Re-login to T3 Connect before removing this device." if category == "auth" else "Could not remove the device from T3 Connect. Retry removal."
            raise DeviceAccessError(message, 409 if category == "auth" else 502) from None

        if found:
            sandbox_id, profile, generation = found[0]
            if _save_link(store, sandbox_id, generation, lambda row: setattr(row, "remote_revoked", True)):
                from ._sandbox import SandboxAdapter
                sandbox_adapter = adapter or SandboxAdapter()
                cleared = False
                try:
                    sandbox_adapter.clear_config(sandbox_id, profile)
                    cleared = True
                except Exception:
                    try:
                        cleared = sandbox_adapter.is_running(sandbox_id, profile) is False
                    except Exception:
                        cleared = False
                if cleared:
                    _save_link(store, sandbox_id, generation, _finish_link_cleanup)
            from ._service import _clear_account
            def finish_disconnect(current):
                if current.disconnect_pending and not any(item.remote_id or item.creation_started for item in current.links):
                    _clear_account(current)
                return current
            _state.modify(store, finish_disconnect)

        inventory, inventory_error = None, None
        try:
            inventory = _inventory(store, protocol, token, user)
        except Exception as exc:
            if getattr(getattr(exc, "category", None), "value", None) == "auth":
                _auth_fence(store, user, token)
                inventory_error = "Device was removed. Re-login to refresh devices."
            else:
                inventory_error = "Device was removed, but refreshed inventory could not be loaded."
        return {"removed_environment_id": environment_id, "source": "factory_sandbox" if found else "external_host",
                "sandbox_id": found[0][0] if found else None, "account": public_view(_state.read(store)),
                "inventory": inventory, "inventory_error": inventory_error}
    finally:
        if owns_protocol:
            protocol.close()
