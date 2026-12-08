"""Start, poll, and cancel the Context7 device flow; an approved flow becomes the saved API key."""

import secrets

from sandbox.host_config import HostConfig

from . import _client, _state
from ._models import Pending, expires_at_iso, is_expired, public_view


class Context7LoginService:
    def __init__(self, store=None, transport=None, host_config=None):
        if store is None:
            from sandbox.apps._store import get_default_store
            store = get_default_store()
        self.store = store
        self.transport = transport
        self.host_config = host_config or HostConfig(store=store)

    def view(self) -> dict:
        return public_view(_state.read(self.store))

    def start(self) -> dict:
        state = _state.read(self.store)
        if state.pending is not None and not is_expired(state.pending.expires_at):
            return public_view(state)
        client_id = state.client_id or _client.register_client(self.transport)
        try:
            raw = _client.start_device(client_id, self.transport)
        except _client.InvalidClient:
            client_id = _client.register_client(self.transport)
            raw = _client.start_device(client_id, self.transport)
        pending = Pending(
            device_code=raw["device_code"],
            user_code=raw["user_code"],
            verification_uri=raw["verification_uri"],
            verification_uri_complete=raw.get("verification_uri_complete"),
            expires_at=expires_at_iso(int(raw["expires_in"])),
            interval=int(raw.get("interval") or 5),
            name=f"factory-{secrets.token_hex(4)}",
        )

        def save(current):
            current.client_id, current.pending = client_id, pending
            return current

        _state.modify(self.store, save)
        return self.view()

    def poll(self) -> dict:
        state = _state.read(self.store)
        pending = state.pending
        if pending is None:
            raise KeyError("No Context7 sign-in is in progress.")
        if is_expired(pending.expires_at):
            self.cancel()
            raise _client.Expired("The Context7 sign-in expired. Start again.")
        if not state.client_id:
            self.cancel()
            raise _client.Unavailable("The Context7 sign-in is no longer configured. Start again.")
        result = _client.poll_device(state.client_id, pending.device_code, self.transport)
        if result["status"] in {"pending", "slow_down"}:
            return self.view()
        if result["status"] == "denied":
            self.cancel()
            raise _client.Denied("Context7 refused the sign-in.")
        if result["status"] == "expired":
            self.cancel()
            raise _client.Expired("The Context7 sign-in expired. Start again.")
        try:
            key = _client.create_api_key(result["access_token"], pending.name, self.transport)
            item = self.host_config.save("context7_api_key", key)
        finally:
            self.cancel()
        return {"pending": None, "connected": True, "item": item}

    def cancel(self) -> dict:
        def clear(current):
            current.pending = None
            return current

        _state.modify(self.store, clear)
        return self.view()
