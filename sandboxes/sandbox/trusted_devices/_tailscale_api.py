"""Tailscale API access: a scoped OAuth client and the tailnet device inventory."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

import httpx

from ._models import TrustedDeviceError
from ._tailscale_models import TailscaleCredentials

TOKEN_URL = "https://api.tailscale.com/api/v2/oauth/token"
API_BASE = "https://api.tailscale.com/api/v2"
_TIMEOUT = 20.0
_CLIENT_ID = re.compile(r"^[^\s\x00-\x1f\x7f]{6,200}$")
_CLIENT_SECRET = re.compile(r"^[^\s\x00-\x1f\x7f]{6,500}$")
_TAILNET = re.compile(r"^(?:-|[A-Za-z0-9.-]{1,253})$")
_DEVICE_ID = re.compile(r"^[A-Za-z0-9]{1,200}$")


class TailscaleAPIError(TrustedDeviceError):
    """A safe-to-show Tailscale API failure; it never carries a token or secret."""

    def __init__(self, message: str, status_code: int = 502, code: str = "tailscale") -> None:
        super().__init__(message, status_code, code)


def valid_client_id(value: str) -> bool:
    return bool(_CLIENT_ID.match(value))


def valid_client_secret(value: str) -> bool:
    return bool(_CLIENT_SECRET.match(value))


def valid_tailnet(value: str) -> bool:
    return bool(_TAILNET.match(value))


def valid_device_id(value: str) -> bool:
    return bool(_DEVICE_ID.match(value))


class TailscaleAPI:
    """Mint a short-lived API token, then read the tailnet's devices."""

    def __init__(self, credentials: TailscaleCredentials) -> None:
        self.credentials = credentials

    def _token(self) -> str:
        try:
            with httpx.Client(timeout=_TIMEOUT, follow_redirects=False) as client:
                response = client.post(
                    TOKEN_URL,
                    data={
                        "client_id": self.credentials.client_id,
                        "client_secret": self.credentials.client_secret,
                        "grant_type": "client_credentials",
                    },
                )
        except httpx.HTTPError:
            raise TailscaleAPIError(
                "Tailscale could not be reached. Check the Factory Host's internet access, then retry.",
                503,
                "offline",
            ) from None
        if response.status_code in (400, 401, 403):
            raise TailscaleAPIError(
                "Tailscale rejected this OAuth client. Create a credential with the devices:core:read scope and save its ID and secret again.",
                422,
                "unauthorized",
            )
        if response.status_code >= 300:
            raise TailscaleAPIError(f"Tailscale returned HTTP {response.status_code} while signing in.", 502)
        try:
            value = response.json().get("access_token")
        except (ValueError, AttributeError):
            value = None
        if not isinstance(value, str) or not value:
            raise TailscaleAPIError("Tailscale returned no API token for this OAuth client.")
        return value

    def _get(self, path: str) -> Any:
        token = self._token()
        try:
            with httpx.Client(timeout=_TIMEOUT, follow_redirects=False) as client:
                response = client.get(f"{API_BASE}{path}", headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError:
            raise TailscaleAPIError(
                "Tailscale could not be reached. Check the Factory Host's internet access, then retry.",
                503,
                "offline",
            ) from None
        if response.status_code in (401, 403):
            raise TailscaleAPIError(
                "Tailscale refused this API request. The OAuth client needs the devices:core:read scope.",
                422,
                "unauthorized",
            )
        if response.status_code == 404:
            raise TailscaleAPIError("Tailscale did not find that tailnet or device.", 404, "protocol")
        if response.status_code == 429:
            raise TailscaleAPIError("Tailscale is rate limiting this Factory. Wait a moment, then retry.", 503)
        if response.status_code >= 300:
            raise TailscaleAPIError(f"Tailscale returned HTTP {response.status_code}.", 502)
        try:
            return response.json()
        except ValueError:
            raise TailscaleAPIError("Tailscale returned a malformed response.") from None

    def list_devices(self) -> list[dict[str, Any]]:
        if not valid_client_id(self.credentials.client_id) or not valid_client_secret(self.credentials.client_secret):
            raise TailscaleAPIError("The Tailscale OAuth client is incomplete.", 422, "unauthorized")
        if not valid_tailnet(self.credentials.tailnet):
            raise TailscaleAPIError("The Tailscale tailnet name is invalid.", 422)
        body = self._get(f"/tailnet/{quote(self.credentials.tailnet, safe='-')}/devices")
        devices = body.get("devices") if isinstance(body, dict) else None
        if not isinstance(devices, list) or any(not isinstance(item, dict) for item in devices):
            raise TailscaleAPIError("Tailscale returned a malformed device list.")
        return devices

    def get_device(self, device_id: str) -> dict[str, Any]:
        if not valid_device_id(device_id):
            raise TailscaleAPIError("The Tailscale device identifier is invalid.", 422)
        body = self._get(f"/device/{quote(device_id, safe='')}")
        if not isinstance(body, dict):
            raise TailscaleAPIError("Tailscale returned a malformed device.")
        return body
