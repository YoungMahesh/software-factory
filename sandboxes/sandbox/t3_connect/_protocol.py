"""HTTP protocol client for T3 Connect's Clerk OAuth and relay APIs."""

from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Mapping
from urllib.parse import quote

import httpx


class ErrorCategory(str, Enum):
    CAPACITY = "capacity"
    AUTH = "auth"
    TRANSIENT = "transient"
    FATAL = "fatal"


class ProtocolError(RuntimeError):
    """Sanitized remote failure; response bodies and credentials are never included."""

    def __init__(self, category: ErrorCategory, operation: str, status: int | None = None):
        self.category = category
        self.operation = operation
        self.status = status
        super().__init__(f"T3 Connect {operation} failed ({category.value})")


class AuthorizationPending(Exception):
    pass


class AuthorizationSlowDown(Exception):
    pass


@dataclass(frozen=True)
class DeviceAuthorization:
    device_code: str
    user_code: str
    verification_uri: str
    verification_uri_complete: str | None
    expires_in: int
    interval: int


@dataclass(frozen=True)
class OAuthToken:
    access_token: str
    refresh_token: str | None
    id_token: str | None
    expires_in: int

    def _claims(self) -> dict:
        try:
            segment = (self.id_token or "").split(".")[1]
            claims = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
            return claims if isinstance(claims, dict) else {}
        except (IndexError, ValueError, TypeError):
            return {}

    @property
    def user_id(self) -> str | None:
        value = self._claims().get("sub")
        return value if isinstance(value, str) and value else None

    @property
    def identity(self) -> str | None:
        """Decode the display identity from the upstream ID token claims."""
        if not self.id_token:
            return None
        try:
            segment = self.id_token.split(".")[1]
            payload = segment + "=" * (-len(segment) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload))
            return next((claims[k] for k in ("email", "preferred_username", "sub")
                         if isinstance(claims.get(k), str) and claims[k]), None)
        except (IndexError, ValueError, TypeError, json.JSONDecodeError):
            return None


def _category(status: int, payload: Any) -> ErrorCategory:
    code = payload.get("code") if isinstance(payload, dict) else None
    error = payload.get("error") if isinstance(payload, dict) else None
    if code == "environment_link_limit_exceeded":
        return ErrorCategory.CAPACITY
    if status in (401, 403) or (isinstance(error, str) and error in {"invalid_grant", "access_denied", "expired_token"}):
        return ErrorCategory.AUTH
    if status == 408 or status == 429 or status >= 500:
        return ErrorCategory.TRANSIENT
    return ErrorCategory.FATAL


class T3ConnectProtocol:
    """Small typed boundary around verified OAuth and relay wire formats."""

    DEFAULT_SCOPES = ("openid", "profile", "email", "offline_access")
    DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"

    def __init__(self, device_authorization_url: str = "https://clerk.t3.codes/oauth/device_authorization",
                 token_url: str = "https://clerk.t3.codes/oauth/token",
                 relay_url: str = "https://relay.t3.codes",
                 client_id: str = "hzxSgY2cH10sDU2r", scopes: tuple[str, ...] = DEFAULT_SCOPES,
                 http_client: httpx.Client | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.device_authorization_url = device_authorization_url
        self.token_url = token_url
        self.relay_url = relay_url.rstrip("/")
        self.client_id = client_id
        self.scopes = scopes
        self._owns_client = http_client is None
        self.http = http_client or httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0))
        self._sleep = sleep
        self._poll_interval = 5
        self._device_deadline: float | None = None

    def close(self) -> None:
        if self._owns_client:
            self.http.close()

    def __enter__(self) -> "T3ConnectProtocol":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @staticmethod
    def _json(response: httpx.Response, operation: str) -> Any:
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError):
            payload = None
        if not response.is_success:
            raise ProtocolError(_category(response.status_code, payload), operation,
                                response.status_code)
        return payload

    def _request(self, method: str, url: str, operation: str, **kwargs: Any) -> httpx.Response:
        try:
            timeout = kwargs.pop("timeout", httpx.Timeout(8.0, connect=3.0))
            return self.http.request(method, url, timeout=timeout, **kwargs)
        except httpx.RequestError:
            raise ProtocolError(ErrorCategory.TRANSIENT, operation) from None

    def device_authorization(self) -> DeviceAuthorization:
        response = self._request("POST", self.device_authorization_url, "device authorization", data={
            "client_id": self.client_id, "scope": " ".join(self.scopes),
        })
        body = self._json(response, "device authorization")
        try:
            result = DeviceAuthorization(body["device_code"], body["user_code"],
                body["verification_uri"], body.get("verification_uri_complete"),
                int(body["expires_in"]), int(body.get("interval", 5)))
            self._poll_interval = result.interval
            self._device_deadline = time.monotonic() + result.expires_in
            return result
        except (TypeError, KeyError, ValueError):
            raise ProtocolError(ErrorCategory.FATAL, "device authorization response") from None

    def _token_request(self, form: Mapping[str, str], operation: str) -> OAuthToken:
        response = self._request("POST", self.token_url, operation, data=form)
        body = self._json(response, operation)
        try:
            return OAuthToken(body["access_token"], body.get("refresh_token"),
                              body.get("id_token"), int(body["expires_in"]))
        except (TypeError, KeyError, ValueError):
            raise ProtocolError(ErrorCategory.FATAL, f"{operation} response") from None

    def poll_token(self, device_code: str, *, timeout: float | None = None) -> OAuthToken:
        deadline = (time.monotonic() + timeout if timeout is not None
                    else self._device_deadline)
        interval = float(self._poll_interval)
        while True:
            if deadline is not None and time.monotonic() >= deadline:
                raise ProtocolError(ErrorCategory.AUTH, "device authorization expired")
            self._sleep(interval)
            response = self._request("POST", self.token_url, "device token polling", data={
                "grant_type": self.DEVICE_GRANT, "device_code": device_code,
                "client_id": self.client_id,
            })
            if response.is_success:
                return self._token_request_from_response(response)
            try:
                body = response.json()
            except ValueError:
                body = {}
            error = body.get("error") if isinstance(body, dict) else None
            if error == "authorization_pending":
                continue
            if error == "slow_down":
                interval += 5
                continue
            if response.status_code >= 500 or response.status_code in (408, 429):
                interval += 5
                continue
            raise ProtocolError(_category(response.status_code, body),
                                "device token polling", response.status_code)

    @staticmethod
    def _token_request_from_response(response: httpx.Response) -> OAuthToken:
        body = response.json()
        try:
            return OAuthToken(body["access_token"], body.get("refresh_token"),
                              body.get("id_token"), int(body["expires_in"]))
        except (TypeError, KeyError, ValueError):
            raise ProtocolError(ErrorCategory.FATAL, "token response") from None

    def refresh_token(self, refresh_token: str) -> OAuthToken:
        return self._token_request({"grant_type": "refresh_token", "refresh_token": refresh_token,
                                    "client_id": self.client_id}, "token refresh")

    def poll_once(self, device_code: str) -> OAuthToken:
        """One nonblocking poll; the durable worker owns expiry and pacing."""
        response = self._request("POST", self.token_url, "device token polling", data={
            "grant_type": self.DEVICE_GRANT, "device_code": device_code,
            "client_id": self.client_id,
        })
        try:
            body = response.json()
        except ValueError:
            body = {}
        error = body.get("error") if isinstance(body, dict) else None
        if error == "authorization_pending":
            raise AuthorizationPending()
        if error == "slow_down":
            raise AuthorizationSlowDown()
        self._json(response, "device token polling")
        return self._token_request_from_response(response)

    def _relay(self, method: str, path: str, access_token: str,
               payload: Mapping[str, Any] | None = None, operation: str = "relay request",
               *, timeout: float = 8.0) -> Any:
        response = self._request(method, self.relay_url + path, operation,
            headers={"Authorization": f"Bearer {access_token}"}, json=payload,
            timeout=httpx.Timeout(timeout, connect=3.0))
        if response.status_code == 204:
            return None
        return self._json(response, operation)

    def list_links(self, access_token: str) -> list[dict[str, Any]]:
        body = self._relay("GET", "/v1/environments", access_token, operation="list links")
        try:
            rows = body["environments"]
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise TypeError("Invalid environment list")
            return rows
        except (TypeError, KeyError):
            raise ProtocolError(ErrorCategory.FATAL, "list links response") from None

    def get_t3chat_link(self, access_token: str) -> dict[str, Any]:
        body = self._relay("GET", "/v1/client/t3chat-link", access_token,
                           operation="get t3chat link")
        if not isinstance(body, dict) or not isinstance(body.get("available"), bool):
            raise ProtocolError(ErrorCategory.FATAL, "get t3chat link response")
        link = body.get("link")
        if link is not None and (not isinstance(link, dict) or link.get("plan") not in {"free", "pro", "premier"}):
            raise ProtocolError(ErrorCategory.FATAL, "get t3chat link response")
        override = body.get("maxTunnelsOverride")
        if override is not None and (isinstance(override, bool) or not isinstance(override, int) or override < 0):
            raise ProtocolError(ErrorCategory.FATAL, "get t3chat link response")
        return body

    def create_link(self, access_token: str, proof: str, *,
                    notifications_enabled: bool = False,
                    live_activities_enabled: bool = False,
                    managed_tunnels_enabled: bool = False,
                    device_id: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"proof": proof,
            "notificationsEnabled": notifications_enabled,
            "liveActivitiesEnabled": live_activities_enabled,
            "managedTunnelsEnabled": managed_tunnels_enabled}
        if device_id is not None:
            payload["deviceId"] = device_id
        result = self._relay("POST", "/v1/client/environment-links", access_token,
                             payload, "create link", timeout=120.0)
        required = ("environmentId", "cloudUserId", "relayIssuer",
                    "environmentCredential", "cloudMintPublicKey")
        if (not isinstance(result, dict) or result.get("ok") is not True or
                any(not isinstance(result.get(key), str) or not result[key] for key in required)):
            raise ProtocolError(ErrorCategory.FATAL, "link response")
        runtime = result.get("endpointRuntime")
        if managed_tunnels_enabled and (not isinstance(runtime, dict) or
                runtime.get("providerKind") != "cloudflare_tunnel" or
                not isinstance(runtime.get("connectorToken"), str) or not runtime["connectorToken"]):
            raise ProtocolError(ErrorCategory.FATAL, "managed endpoint response")
        return result

    def create_challenge(self, access_token: str, *, managed_tunnels_enabled: bool = True,
                         notifications_enabled: bool = True,
                         live_activities_enabled: bool = True) -> dict[str, Any]:
        result = self._relay("POST", "/v1/client/environment-link-challenges", access_token, {
            "notificationsEnabled": notifications_enabled,
            "liveActivitiesEnabled": live_activities_enabled,
            "managedTunnelsEnabled": managed_tunnels_enabled,
        }, "create link challenge")
        if not isinstance(result, dict) or not isinstance(result.get("challenge"), str):
            raise ProtocolError(ErrorCategory.FATAL, "link challenge response")
        return result

    def delete_link(self, access_token: str, environment_id: str) -> None:
        try:
            self._relay("DELETE", f"/v1/client/environment-links/{quote(environment_id, safe='')}",
                        access_token, operation="delete link")
        except ProtocolError as exc:
            if exc.status != 404:
                raise

    def release_tunnel(self, access_token: str, environment_id: str) -> None:
        self._relay("DELETE", f"/v1/client/environment-links/{quote(environment_id, safe='')}/tunnel",
                    access_token, operation="release tunnel")
