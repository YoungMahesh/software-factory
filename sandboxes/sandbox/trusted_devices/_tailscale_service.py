"""The Tailscale connection, Factory Host enrollment, and tailnet device scanning."""

from __future__ import annotations

import ipaddress
import re
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from .._masking import mask_hint
from ..host_config import _factory_host
from ..host_config._errors import Rejected, Unavailable
from . import _state, _tailnet, _tailscale_api, _tailscale_host, _tailscale_state
from ._models import DeviceRecord, TrustedDeviceError, now_iso
from ._tailscale_models import (
    TailscaleCredentials,
    TailscaleHost,
    TailscalePeer,
    TailscaleState,
)

_HOSTNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_AUTH_KEY = re.compile(r"^tskey-[A-Za-z0-9_-]{6,500}$")
_ONLINE_SECONDS = 300


def _error(message: str, status_code: int = 409, code: str = "tailscale") -> TrustedDeviceError:
    return TrustedDeviceError(message, status_code, code)


def _clean(value: Any, label: str, limit: int) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        raise _error(f"Enter the Tailscale {label}.", 422)
    if len(text) > limit or any(character.isspace() for character in text):
        raise _error(f"The Tailscale {label} is invalid.", 422)
    return text


def _configured(state: TailscaleState) -> bool:
    return bool(state.credentials.client_id and state.credentials.client_secret)


def _api(state: TailscaleState) -> _tailscale_api.TailscaleAPI:
    return _tailscale_api.TailscaleAPI(state.credentials)


def view(store) -> dict[str, Any]:
    state = _tailscale_state.read(store)
    credentials = state.credentials
    return {
        "configured": _configured(state),
        "client_id": credentials.client_id,
        "tailnet": credentials.tailnet or "-",
        "client_secret_set": bool(credentials.client_secret),
        "client_secret_hint": mask_hint(credentials.client_secret) if credentials.client_secret else None,
        "verified_at": credentials.verified_at,
        "scanned_at": state.scanned_at,
        "host": state.host.model_dump(),
    }


def save(store, client_id: Any, client_secret: Any, tailnet: Any = "-", *, api=None) -> dict[str, Any]:
    """Verify and store one read-only OAuth client; an unchanged secret may be left blank."""
    current = _tailscale_state.read(store)
    identifier = _clean(client_id, "OAuth client ID", 200)
    name = _clean(tailnet or "-", "tailnet name", 253)
    if not _tailscale_api.valid_client_id(identifier):
        raise _error("The Tailscale OAuth client ID is invalid.", 422)
    if not _tailscale_api.valid_tailnet(name):
        raise _error("Use a tailnet name such as example.com, or - for the credential's own tailnet.", 422)
    secret = client_secret.strip() if isinstance(client_secret, str) else ""
    secret = secret or current.credentials.client_secret
    if not secret:
        raise _error("Enter the Tailscale OAuth client secret.", 422)
    if not _tailscale_api.valid_client_secret(secret):
        raise _error("The Tailscale OAuth client secret is invalid.", 422)
    credentials = TailscaleCredentials(client_id=identifier, client_secret=secret, tailnet=name)
    (api or _tailscale_api.TailscaleAPI(credentials)).list_devices()
    credentials.verified_at = now_iso()
    credentials.updated_at = credentials.verified_at

    def store_credentials(state: TailscaleState) -> TailscaleState:
        state.credentials = credentials
        state.peers = []
        state.scanned_at = None
        return state

    _tailscale_state.modify(store, store_credentials)
    return view(store)


def remove(store) -> dict[str, Any]:
    """Stop using the Tailscale API; the Factory Host stays joined to its tailnet."""
    def clear(state: TailscaleState) -> TailscaleState:
        state.credentials = TailscaleCredentials()
        state.peers = []
        state.scanned_at = None
        return state

    _tailscale_state.modify(store, clear)
    return view(store)


def _refresh_host(store) -> TailscaleState:
    previous = _tailscale_state.read(store).host
    try:
        host, peers = _tailscale_host.read_status()
    except (Rejected, Unavailable) as exc:
        host = TailscaleHost(
            installed=previous.installed,
            connected=False,
            error=str(exc),
            checked_at=now_iso(),
        )
        peers = []

    def store_host(state: TailscaleState) -> TailscaleState:
        state.host = host
        state.peers = peers
        return state

    return _tailscale_state.modify(store, store_host)


def check_host(store) -> dict[str, Any]:
    _refresh_host(store)
    return view(store)


def install_host(store) -> dict[str, Any]:
    if _factory_host.load() is None:
        raise _error("Save and verify the Factory Host connection before installing Tailscale.", 409)
    try:
        _tailscale_host.install()
    except (Rejected, Unavailable) as exc:
        raise _error(f"Tailscale installation failed: {_detail(exc)}", 502, "offline") from None
    _refresh_host(store)
    return view(store)


def join_host(store, auth_key: Any, hostname: Any = "") -> dict[str, Any]:
    if _factory_host.load() is None:
        raise _error("Save and verify the Factory Host connection before joining Tailscale.", 409)
    key = auth_key.strip() if isinstance(auth_key, str) else ""
    if not _AUTH_KEY.match(key):
        raise _error("Paste a Tailscale auth key that starts with tskey-.", 422)
    name = hostname.strip() if isinstance(hostname, str) and hostname.strip() else "software-factory"
    if not _HOSTNAME.match(name):
        raise _error("Use a Tailscale hostname with letters, digits, and hyphens.", 422)
    current = _refresh_host(store).host
    if current.connected:
        return view(store)
    try:
        _tailscale_host.up(key, name)
    except (Rejected, Unavailable) as exc:
        _refresh_host(store)
        raise _error(f"The Factory Host did not join the tailnet: {_detail(exc)}", 502, "offline") from None
    host = _refresh_host(store).host
    if not host.connected:
        raise _error(host.error or "The Factory Host did not join the tailnet.", 502, "offline")
    return view(store)


def scan(store, *, api=None) -> dict[str, Any]:
    state = _tailscale_state.read(store)
    if not _configured(state):
        raise _error("Connect Tailscale in Factory Settings before scanning devices.", 409)
    devices = (api or _api(state)).list_devices()
    state = _refresh_host(store)
    records = [row for row in _state.read(store).devices if row.access_state != "removed"]
    rows = [_scan_row(item, state, records) for item in devices]
    rows.sort(key=lambda row: (_STATUS_ORDER.get(row["status"], 9), row["name"].casefold()))

    def mark_scanned(value: TailscaleState) -> TailscaleState:
        value.credentials.verified_at = now_iso()
        value.scanned_at = now_iso()
        return value

    state = _tailscale_state.modify(store, mark_scanned)
    return {"host": state.host.model_dump(), "devices": rows, "scanned_at": state.scanned_at}


_STATUS_ORDER = {"connected": 0, "ready": 1, "needs_approval": 2, "unreachable": 3, "offline": 4}


def _scan_row(device: dict[str, Any], state: TailscaleState, records: list[DeviceRecord]) -> dict[str, Any]:
    node_id = _text(device.get("nodeId")) or _text(device.get("id")) or ""
    device_id = _text(device.get("id")) or node_id
    dns_name = _text(device.get("name"))
    hostname = _text(device.get("hostname")) or (dns_name or "").split(".")[0] or "Tailscale device"
    addresses = _addresses(device.get("addresses"))
    peer = _peer_for_addresses(state.peers, addresses)
    authorized = device.get("authorized") is not False
    last_seen = _text(device.get("lastSeen"))
    online = peer.online if peer else _recent(last_seen)
    reachable = bool(peer and peer.online)
    record = _linked_record(records, device_id, hostname, dns_name, addresses)
    status = (
        "connected" if record is not None
        else "needs_approval" if not authorized
        else "ready" if online and reachable
        else "unreachable" if online
        else "offline"
    )
    return {
        "id": device_id,
        "node_id": node_id,
        "name": hostname[:120],
        "hostname": hostname[:120],
        "dns_name": dns_name,
        "os": _text(device.get("os")),
        "addresses": addresses,
        "tags": _texts(device.get("tags")),
        "user": _text(device.get("user")),
        "authorized": authorized,
        "last_seen": last_seen,
        "client_version": _text(device.get("clientVersion")),
        "online": online,
        "reachable": reachable,
        "route": "direct" if peer and peer.direct else "relay" if peer and peer.relay else "unknown",
        "relay": peer.relay if peer else None,
        "is_factory_host": _is_factory_host(state.host, node_id, dns_name, addresses),
        "trusted_device_id": record.id if record else None,
        "status": status,
    }


def link_probe(store, pairing_url: str, device_id: str) -> dict[str, Any]:
    """Bind a scanned Tailscale device to the Pairing URL Factory is about to use, once."""
    linked = verify_pairing_device(store, device_id, pairing_url)
    records = [row for row in _state.read(store).devices if row.access_state != "removed"]
    existing = _linked_record(records, linked["device_id"], linked["name"], linked.get("dns_name"), linked["addresses"])
    if existing is not None:
        raise _error(f"{linked['name']} is already connected as a Trusted Device. Test or remove it below instead.", 409)
    return linked


def verify_pairing_device(store, device_id: str, pairing_url: str, *, api=None) -> dict[str, Any]:
    """Prove a Pairing URL names the scanned Tailscale device before contacting it."""
    state = _tailscale_state.read(store)
    if not _configured(state):
        raise _error("Connect Tailscale in Factory Settings before connecting a scanned device.", 409)
    if not _tailscale_api.valid_device_id(device_id or ""):
        raise _error("Choose a Tailscale device to connect.", 422)
    device = (api or _api(state)).get_device(device_id)
    origin = _tailnet.pairing_origin(pairing_url)
    if origin is None:
        raise _error("Enter the Pairing URL shown by T3 Code on the device.", 422)
    hostname = urlsplit(origin).hostname or ""
    addresses = _addresses(device.get("addresses"))
    dns_name = _text(device.get("name"))
    plain = _text(device.get("hostname")) or (dns_name or "").split(".")[0]
    if _is_factory_host(state.host, _text(device.get("nodeId")) or "", dns_name, addresses):
        raise _error("This is the Factory Host. Choose the computer you want it to reach.", 422)
    if not _names_device(hostname, addresses, dns_name, plain):
        expected = ", ".join(addresses) or dns_name or plain or "its Tailscale address"
        raise _error(
            f"The Pairing URL names {hostname}, but Tailscale device {plain or device_id} is {expected}. "
            "Open T3 Code on that device and copy its Pairing URL.",
            422,
        )
    return {
        "device_id": _text(device.get("id")) or device_id,
        "name": (plain or dns_name or "Tailscale device")[:120],
        "addresses": addresses,
        "dns_name": dns_name,
    }


def check_connection(store, row: DeviceRecord) -> dict[str, Any] | None:
    """Measure the Factory Backend's own path to a linked device, separately from command access."""
    if not row.tailscale:
        return None
    state = _tailscale_state.read(store)
    origin = row.origin.rstrip("/")
    peer = _peer_for_origin(state.peers, origin)
    result: dict[str, Any] = {
        "reachable": False,
        "latency_ms": None,
        "route": "direct" if peer and peer.direct else "relay" if peer and peer.relay else "unknown",
        "relay": peer.relay if peer else None,
        "t3_version": None,
        "environment_id": None,
        "error": None,
        "checked_at": now_iso(),
    }
    if origin.startswith("http://"):
        try:
            _tailnet.verified_origin(origin)
        except TrustedDeviceError as exc:
            result["error"] = str(exc)
            return result
    started = time.monotonic()
    try:
        with httpx.Client(timeout=5.0, follow_redirects=False) as client:
            response = client.get(f"{origin}/.well-known/t3/environment")
        result["latency_ms"] = max(0, round((time.monotonic() - started) * 1000))
        result["reachable"] = response.status_code == 200
        if response.status_code == 200:
            body = response.json()
            if isinstance(body, dict):
                result["t3_version"] = _text(body.get("serverVersion"))
                result["environment_id"] = _text(body.get("environmentId"))
        else:
            result["error"] = f"T3 answered HTTP {response.status_code}."
    except (httpx.HTTPError, ValueError):
        result["error"] = "The Factory Backend could not reach this device over Tailscale."
    return result


def _linked_record(
    records: list[DeviceRecord], device_id: str, hostname: str, dns_name: str | None, addresses: list[str],
) -> DeviceRecord | None:
    names = {hostname.casefold(), (dns_name or "").casefold().rstrip(".")} - {""}
    for row in records:
        link = row.tailscale if isinstance(row.tailscale, dict) else {}
        if link.get("device_id") == device_id:
            return row
        host = (urlsplit(row.origin).hostname or "").casefold().rstrip(".")
        if host and (host in {item.casefold() for item in addresses} or host in names):
            return row
    return None


def _names_device(hostname: str, addresses: list[str], dns_name: str | None, plain: str | None) -> bool:
    candidate = hostname.casefold().rstrip(".")
    expected = {item.casefold() for item in addresses}
    if dns_name:
        expected.add(dns_name.casefold().rstrip("."))
    if plain:
        expected.add(plain.casefold())
    if candidate in expected:
        return True
    try:
        normalized = str(ipaddress.ip_address(hostname))
    except ValueError:
        return False
    return any(_normalized_address(item) == normalized for item in addresses)


def _normalized_address(value: str) -> str | None:
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def _peer_for_addresses(peers: list[TailscalePeer], addresses: list[str]) -> TailscalePeer | None:
    wanted = set(addresses)
    return next((peer for peer in peers if wanted.intersection(peer.addresses)), None)


def _peer_for_origin(peers: list[TailscalePeer], origin: str) -> TailscalePeer | None:
    host = (urlsplit(origin).hostname or "").casefold().rstrip(".")
    return next(
        (
            peer for peer in peers
            if host in {item.casefold() for item in peer.addresses}
            or host in {(peer.dns_name or "").casefold().rstrip("."), peer.hostname.casefold()}
        ),
        None,
    )


def _is_factory_host(host: TailscaleHost, node_id: str, dns_name: str | None, addresses: list[str]) -> bool:
    if not host.connected:
        return False
    if host.id and node_id and host.id == node_id:
        return True
    if host.dns_name and dns_name and host.dns_name.casefold() == dns_name.casefold().rstrip("."):
        return True
    return bool(set(host.addresses).intersection(addresses))


def _recent(value: str | None) -> bool:
    if not value:
        return False
    from datetime import UTC, datetime

    try:
        seen = datetime.fromisoformat(value)
    except ValueError:
        return False
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=UTC)
    return (datetime.now(UTC) - seen).total_seconds() <= _ONLINE_SECONDS


def _addresses(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and _normalized_address(item)][:10]


def _texts(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item)[:120] for item in value if isinstance(item, str) and item][:20]


def _text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()[:300]
    return text or None


def _detail(exc: Exception) -> str:
    text = str(exc).strip().splitlines()
    line = text[0] if text else "the command failed."
    return re.sub(r"tskey-[A-Za-z0-9_-]+", "tskey-…", line)[:300]
