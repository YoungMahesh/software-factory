"""The Tailscale connection, host enrollment, and scanned-device Connect flow."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import ClassVar

import pytest
from sandbox.host_config import _factory_host
from sandbox.trusted_devices import (
    _host_access,
    _service,
    _state,
    _tailnet,
    _tailscale_api,
    _tailscale_host,
    _tailscale_service,
)
from sandbox.trusted_devices._models import (
    DeviceRecord,
    DeviceState,
    TrustedDeviceError,
)
from sandbox.trusted_devices._tailscale_api import TailscaleAPIError
from sandbox.trusted_devices._tailscale_models import TailscaleHost, TailscalePeer

from .conftest import FakeClient, FakeConnection

DEVICE_ID = "n123"
TAILNET_IP = "100.64.0.9"
PAIRING = f"http://{TAILNET_IP}:3773/pair#token=once"


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def api_device(**overrides) -> dict:
    value = {
        "id": DEVICE_ID,
        "nodeId": DEVICE_ID,
        "name": "studio.tail.ts.net",
        "hostname": "studio",
        "addresses": [TAILNET_IP],
        "os": "linux",
        "authorized": True,
        "lastSeen": _now(),
        "clientVersion": "1.80.0",
        "tags": ["tag:laptop"],
        "user": "owner@example.com",
    }
    value.update(overrides)
    return value


class FakeAPI:
    def __init__(self, devices: list[dict] | None = None) -> None:
        self.devices = devices if devices is not None else [api_device()]
        self.failure: Exception | None = None

    def list_devices(self) -> list[dict]:
        if self.failure:
            raise self.failure
        return self.devices

    def get_device(self, device_id: str) -> dict:
        if self.failure:
            raise self.failure
        return next(item for item in self.devices if item["id"] == device_id)


def connected_host() -> TailscaleHost:
    return TailscaleHost(
        installed=True, connected=True, id="n-host", hostname="factory",
        dns_name="factory.tail.ts.net", addresses=["100.64.0.5"], version="1.80.0",
        tailnet="tail.ts.net", checked_at=_now(),
    )


def direct_peer(**overrides) -> TailscalePeer:
    value = TailscalePeer(
        id=DEVICE_ID, hostname="studio", dns_name="studio.tail.ts.net", os="linux",
        addresses=[TAILNET_IP], online=True, direct=True, relay=None, last_seen=_now(),
    )
    return value.model_copy(update=overrides)


@pytest.fixture
def tailscale(store, factory, monkeypatch):
    """A verified account, a connected Factory Host, and a direct peer for the studio."""
    api = FakeAPI()
    _tailscale_service.save(store, "kClientId123", "tskey-client-secret-value", "tail.ts.net", api=api)
    monkeypatch.setattr(_tailscale_host, "read_status", lambda: (connected_host(), [direct_peer()]))
    monkeypatch.setattr(_tailscale_service, "_api", lambda state: api)
    _tailscale_service.check_host(store)
    return {"api": api}


def _add_installed_record(store, *, device_id: str = DEVICE_ID) -> str:
    row = DeviceRecord(
        id="a" * 32,
        name="studio",
        environment_id="env-1",
        origin=f"http://{TAILNET_IP}:3773",
        tailscale={"device_id": device_id, "name": "studio", "addresses": [TAILNET_IP]},
        access_state="installed",
        status="ready",
    )

    def add(state: DeviceState) -> DeviceState:
        state.devices = [row]
        return state

    _state.modify(store, add)
    return row.id


def test_save_verifies_and_masks_the_scoped_oauth_client(store):
    api = FakeAPI()
    result = _tailscale_service.save(store, "kClientId123", "tskey-client-secret-value", "tail.ts.net", api=api)
    assert result["configured"] is True
    assert result["client_secret_set"] is True
    assert result["client_secret_hint"].endswith("alue")
    assert "tskey-client-secret-value" not in json.dumps(result)
    stored = _tailscale_service._tailscale_state.read(store).credentials
    assert stored.client_secret == "tskey-client-secret-value"

    result = _tailscale_service.save(store, "kClientId123", "", "tail.ts.net", api=api)
    assert result["client_secret_set"] is True
    assert _tailscale_service._tailscale_state.read(store).credentials.client_secret == "tskey-client-secret-value"


def test_save_keeps_the_old_credentials_when_tailscale_rejects_the_new_ones(store):
    api = FakeAPI()
    _tailscale_service.save(store, "kClientId123", "tskey-client-secret-value", "-", api=api)
    rejected = FakeAPI()
    rejected.failure = TailscaleAPIError("Tailscale rejected this OAuth client.", 422, "unauthorized")
    with pytest.raises(TrustedDeviceError):
        _tailscale_service.save(store, "kOtherClient", "tskey-other-secret", "-", api=rejected)
    stored = _tailscale_service._tailscale_state.read(store).credentials
    assert stored.client_id == "kClientId123"
    assert stored.client_secret == "tskey-client-secret-value"


def test_remove_stops_api_access_but_keeps_the_joined_host(store, tailscale):
    result = _tailscale_service.remove(store)
    assert result["configured"] is False
    assert result["host"]["connected"] is True
    assert _tailscale_service._tailscale_state.read(store).peers == []


def test_scan_marks_connected_ready_unreachable_and_offline_devices(store, tailscale, monkeypatch):
    _add_installed_record(store)
    ready = api_device(id="n456", nodeId="n456", hostname="desk", name="desk.tail.ts.net", addresses=["100.64.0.10"], lastSeen=_now())
    unreachable = api_device(id="n999", nodeId="n999", hostname="away", name="away.tail.ts.net", addresses=["100.64.0.12"], lastSeen=_now())
    offline = api_device(id="n789", nodeId="n789", hostname="old", name="old.tail.ts.net", addresses=["100.64.0.11"], lastSeen="2020-01-01T00:00:00Z")
    tailscale["api"].devices = [api_device(), ready, unreachable, offline]
    peer = direct_peer(id="n456", hostname="desk", addresses=["100.64.0.10"], online=True, direct=False, relay="fra")
    monkeypatch.setattr(_tailscale_host, "read_status", lambda: (connected_host(), [direct_peer(), peer]))

    result = _tailscale_service.scan(store, api=tailscale["api"])
    rows = {row["id"]: row for row in result["devices"]}
    assert rows[DEVICE_ID]["status"] == "connected"
    assert rows[DEVICE_ID]["trusted_device_id"] == "a" * 32
    assert rows[DEVICE_ID]["route"] == "direct"
    assert rows["n456"]["status"] == "ready"
    assert rows["n456"]["route"] == "relay"
    assert rows["n456"]["relay"] == "fra"
    assert rows["n999"]["status"] == "unreachable"
    assert rows["n789"]["status"] == "offline"
    assert rows["n789"]["online"] is False
    assert result["host"]["connected"] is True


def test_scan_refuses_without_a_saved_tailscale_connection(store):
    with pytest.raises(TrustedDeviceError) as error:
        _tailscale_service.scan(store, api=FakeAPI())
    assert "Connect Tailscale" in str(error.value)


def test_host_install_requires_the_saved_factory_host_and_reports_the_joined_node(store, monkeypatch):
    monkeypatch.setattr(_factory_host, "load", lambda: None)
    with pytest.raises(TrustedDeviceError):
        _tailscale_service.install_host(store)

    monkeypatch.setattr(_factory_host, "load", lambda: FakeConnection())
    installed: list[bool] = []
    monkeypatch.setattr(_tailscale_host, "install", lambda: installed.append(True) or "installed")
    monkeypatch.setattr(_tailscale_host, "read_status", lambda: (connected_host(), []))
    result = _tailscale_service.install_host(store)
    assert installed == [True]
    assert result["host"]["installed"] is True
    assert result["host"]["connected"] is True


def test_install_uses_the_official_script_and_checks_curl_first(monkeypatch):
    calls: list[dict] = []

    def run(command, *, timeout=20, stdin=None):
        calls.append({"command": command, "timeout": timeout, "stdin": stdin})
        return ""

    monkeypatch.setattr(_host_access, "run", run)
    _tailscale_host.install()
    assert "curl -fsSL" in calls[0]["command"]
    assert "https://tailscale.com/install.sh" in calls[0]["command"]
    assert "| $SUDO sh" not in calls[0]["command"]


def test_join_host_keeps_the_auth_key_out_of_the_shell_command(monkeypatch):
    calls: list[dict] = []

    def run(command, *, timeout=20, stdin=None):
        calls.append({"command": command, "timeout": timeout, "stdin": stdin})
        return ""

    monkeypatch.setattr(_host_access, "run", run)
    _tailscale_host.up("tskey-auth-one", "factory-node")
    assert calls[0]["stdin"] == "tskey-auth-one"
    assert "tskey-auth-one" not in calls[0]["command"]
    assert "--auth-key=file:" in calls[0]["command"]
    assert "--hostname=factory-node" in calls[0]["command"]


def test_join_host_validates_and_reports_an_offline_host(store, monkeypatch):
    monkeypatch.setattr(_factory_host, "load", lambda: FakeConnection())
    with pytest.raises(TrustedDeviceError):
        _tailscale_service.join_host(store, "not-a-key")

    disconnected = TailscaleHost(installed=True, connected=False, error="The Factory Host is not signed in to Tailscale.")
    monkeypatch.setattr(_tailscale_host, "read_status", lambda: (disconnected, []))
    monkeypatch.setattr(_tailscale_host, "up", lambda key, name: "")
    with pytest.raises(TrustedDeviceError) as error:
        _tailscale_service.join_host(store, "tskey-auth-one")
    assert "not signed in" in str(error.value)


def test_parse_status_reads_the_host_and_direct_or_relayed_peers():
    payload = {
        "Version": "1.80.0",
        "BackendState": "Running",
        "Self": {"ID": "n-host", "HostName": "factory", "DNSName": "factory.tail.ts.net.", "TailscaleIPs": ["100.64.0.5"]},
        "CurrentTailnet": {"Name": "tail.ts.net"},
        "Peer": {
            "key": {
                "ID": "n123", "HostName": "studio", "DNSName": "studio.tail.ts.net.", "OS": "linux",
                "TailscaleIPs": ["100.64.0.9"], "Online": True, "CurAddr": "203.0.113.9:41641", "Relay": "fra",
            }
        },
    }
    host, peers = _tailscale_host.parse_status(json.dumps(payload))
    assert host.connected is True
    assert host.dns_name == "factory.tail.ts.net"
    assert host.addresses == ["100.64.0.5"]
    assert peers[0].direct is True
    assert peers[0].relay == "fra"

    host, peers = _tailscale_host.parse_status(_tailscale_host.MISSING)
    assert host.installed is False and peers == []
    host, peers = _tailscale_host.parse_status(f"{_tailscale_host.ERROR}\nsudo: a password is required")
    assert host.installed is True
    assert "sudo" in host.error


def test_pairing_url_must_name_the_scanned_device_before_factory_contacts_it(store, tailscale, monkeypatch):
    monkeypatch.setattr(_host_access, "route_interface", lambda address: "tailscale0")
    client = FakeClient()
    client.probe_result["session"]["httpBaseUrl"] = f"http://{TAILNET_IP}:3773"
    client.probe_result["session"]["wsBaseUrl"] = f"ws://{TAILNET_IP}:3773"
    with pytest.raises(TrustedDeviceError) as error:
        _service.probe(store, "http://100.64.0.10:3773/pair#token=once", tailscale_device_id=DEVICE_ID, client=client)
    assert TAILNET_IP in str(error.value)
    assert client.probed == []

    result = _service.probe(store, PAIRING, tailscale_device_id=DEVICE_ID, client=client)
    assert result["device"]["tailscale"]["device_id"] == DEVICE_ID
    assert client.probed == [(PAIRING, f"http://{TAILNET_IP}:3773")]


def test_a_second_connect_for_the_same_tailscale_device_is_refused(store, tailscale, monkeypatch):
    monkeypatch.setattr(_host_access, "route_interface", lambda address: "tailscale0")
    client = FakeClient()
    client.probe_result["session"]["httpBaseUrl"] = f"http://{TAILNET_IP}:3773"
    client.probe_result["session"]["wsBaseUrl"] = f"ws://{TAILNET_IP}:3773"
    _service.probe(store, PAIRING, tailscale_device_id=DEVICE_ID, client=client)
    _add_installed_record(store)
    with pytest.raises(TrustedDeviceError) as error:
        _service.probe(store, PAIRING, tailscale_device_id=DEVICE_ID, client=client)
    assert "already connected" in str(error.value)


def test_a_manually_added_device_cannot_be_connected_again_through_its_tailnet_entry(store, tailscale, monkeypatch):
    monkeypatch.setattr(_host_access, "route_interface", lambda address: "tailscale0")
    client = FakeClient()
    client.probe_result["session"]["httpBaseUrl"] = f"http://{TAILNET_IP}:3773"
    client.probe_result["session"]["wsBaseUrl"] = f"ws://{TAILNET_IP}:3773"
    _service.probe(store, PAIRING, client=client)
    with pytest.raises(TrustedDeviceError) as error:
        _service.probe(store, PAIRING, tailscale_device_id=DEVICE_ID, client=client)
    assert "already connected" in str(error.value)


def test_the_factory_host_itself_cannot_be_connected(store, tailscale):
    tailscale["api"].devices = [api_device(id="nhost", nodeId="nhost", hostname="factory", name="factory.tail.ts.net", addresses=["100.64.0.5"])]
    with pytest.raises(TrustedDeviceError) as error:
        _tailscale_service.verify_pairing_device(store, "nhost", "http://100.64.0.5:3773/pair#token=once")
    assert "This is the Factory Host" in str(error.value)


class FakeTSResponse:
    def __init__(self, status: int, body: dict) -> None:
        self.status_code = status
        self.body = body

    def json(self):
        return self.body


class FakeTSClient:
    posts: ClassVar[list[tuple[str, dict]]] = []
    gets: ClassVar[list[tuple[str, dict]]] = []
    token = FakeTSResponse(200, {"access_token": "api-token"})
    devices = FakeTSResponse(200, {"devices": [api_device()]})

    def __init__(self, *args, **kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False

    def post(self, url, data):
        self.posts.append((url, dict(data)))
        return self.token

    def get(self, url, headers):
        self.gets.append((url, dict(headers)))
        return self.devices


def test_api_client_mints_a_token_and_reads_the_tailnet_devices(monkeypatch):
    FakeTSClient.posts = []
    FakeTSClient.gets = []
    monkeypatch.setattr(_tailscale_api.httpx, "Client", FakeTSClient)
    credentials = _tailscale_api.TailscaleCredentials(
        client_id="kClientId123", client_secret="tskey-client-secret-value", tailnet="tail.ts.net",
    )
    devices = _tailscale_api.TailscaleAPI(credentials).list_devices()
    assert devices[0]["id"] == DEVICE_ID
    assert FakeTSClient.posts == [(
        "https://api.tailscale.com/api/v2/oauth/token",
        {"client_id": "kClientId123", "client_secret": "tskey-client-secret-value", "grant_type": "client_credentials"},
    )]
    assert FakeTSClient.gets == [(
        "https://api.tailscale.com/api/v2/tailnet/tail.ts.net/devices",
        {"Authorization": "Bearer api-token"},
    )]

    FakeTSClient.token = FakeTSResponse(401, {})
    with pytest.raises(TrustedDeviceError) as error:
        _tailscale_api.TailscaleAPI(credentials).list_devices()
    assert "devices:core:read" in str(error.value)
    FakeTSClient.token = FakeTSResponse(200, {"access_token": "api-token"})


class FakeResponse:
    def __init__(self, status: int = 200) -> None:
        self.status_code = status

    def json(self):
        return {"environmentId": "env-1", "serverVersion": "0.1.15"}


class FakeHTTP:
    response = FakeResponse()
    urls: ClassVar[list[str]] = []

    def __init__(self, *args, **kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args) -> bool:
        return False

    def get(self, url: str):
        self.urls.append(url)
        return self.response


def test_connection_check_measures_the_backend_path_and_reports_the_route(store, tailscale, monkeypatch):
    row = DeviceRecord(
        id="a" * 32, name="studio", environment_id="env-1", origin=f"http://{TAILNET_IP}:3773",
        tailscale={"device_id": DEVICE_ID, "name": "studio", "addresses": [TAILNET_IP]},
    )
    monkeypatch.setattr(_tailnet, "verified_origin", lambda origin: origin)
    monkeypatch.setattr(_tailscale_service.httpx, "Client", FakeHTTP)
    result = _tailscale_service.check_connection(store, row)
    assert result is not None
    assert result["reachable"] is True
    assert result["route"] == "direct"
    assert result["environment_id"] == "env-1"
    assert isinstance(result["latency_ms"], int)

    FakeHTTP.response = FakeResponse(503)
    result = _tailscale_service.check_connection(store, row)
    assert result is not None
    assert result["reachable"] is False
    assert "HTTP 503" in result["error"]
    FakeHTTP.response = FakeResponse()
