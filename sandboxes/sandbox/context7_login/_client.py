"""Context7's device authorization and API-key creation, with fixed and secret-free errors."""

import httpx

BASE_URL = "https://context7.com"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class Unavailable(Exception):
    """Context7 could not be reached or answered unexpectedly; the flow can be retried."""


class InvalidClient(Exception):
    """The registered OAuth client is no longer accepted; register a new one once."""


class Denied(Exception):
    """The operator denied the sign-in, or the teamspace refuses API keys."""


class Expired(Exception):
    """The device code expired; start a new sign-in."""


def _post(path: str, *, data=None, json=None, headers=None, transport=None) -> httpx.Response:
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
            return client.post(f"{BASE_URL}{path}", data=data, json=json, headers=headers)
    except (httpx.HTTPError, OSError):
        raise Unavailable("Context7 could not be reached. Try again.") from None


def register_client(transport=None) -> str:
    """Register one public OAuth client for this Factory Host; the device flow returns an API key, not OAuth tokens."""
    response = _post("/api/oauth/register", json={
        "client_name": "Software Factory",
        "redirect_uris": ["http://localhost/callback"],
        "grant_types": ["authorization_code", DEVICE_GRANT],
        "token_endpoint_auth_method": "none",
    }, transport=transport)
    if response.status_code not in (200, 201):
        raise Unavailable("Context7 did not register this Factory. Try again.")
    try:
        client_id = response.json().get("client_id")
    except (ValueError, AttributeError):
        client_id = None
    if not isinstance(client_id, str) or not client_id:
        raise Unavailable("Context7 did not register this Factory. Try again.")
    return client_id


def start_device(client_id: str, transport=None) -> dict:
    response = _post("/api/oauth/device/code", data={
        "client_id": client_id, "hostname": "software-factory",
    }, transport=transport)
    if response.status_code in (400, 401):
        raise InvalidClient("Context7 did not accept the registered client.")
    if response.status_code != 200:
        raise Unavailable("Context7 did not start the sign-in. Try again.")
    try:
        raw = response.json()
    except ValueError:
        raise Unavailable("Context7 did not start the sign-in. Try again.") from None
    required = ("device_code", "user_code", "verification_uri", "expires_in", "interval")
    if not isinstance(raw, dict) or any(not raw.get(name) for name in required):
        raise Unavailable("Context7 did not start the sign-in. Try again.")
    if raw.get("verification_uri_complete") is not None and not isinstance(raw["verification_uri_complete"], str):
        raise Unavailable("Context7 did not start the sign-in. Try again.")
    return raw


def poll_device(client_id: str, device_code: str, transport=None) -> dict:
    response = _post("/api/oauth/device/token", data={
        "grant_type": DEVICE_GRANT, "device_code": device_code, "client_id": client_id,
    }, transport=transport)
    if response.status_code == 200:
        try:
            access = response.json().get("access_token")
        except (ValueError, AttributeError):
            access = None
        if not isinstance(access, str) or not access:
            raise Unavailable("Context7 returned an unreadable answer.")
        return {"status": "approved", "access_token": access}
    if response.status_code == 429 or response.status_code >= 500:
        raise Unavailable("Context7 is temporarily unavailable. Try again.")
    try:
        error = response.json().get("error")
    except (ValueError, AttributeError):
        error = None
    statuses = {
        "authorization_pending": "pending",
        "slow_down": "slow_down",
        "access_denied": "denied",
        "expired_token": "expired",
    }
    if error not in statuses:
        raise Unavailable("Context7 did not complete the sign-in. Try again.")
    return {"status": statuses[error]}


def create_api_key(access_token: str, name: str, transport=None) -> str:
    response = _post("/api/dashboard/api-keys", json={"name": name}, headers={
        "Authorization": f"Bearer {access_token}",
    }, transport=transport)
    if response.status_code == 403:
        raise Denied("Context7 refused an API key. Your teamspace may require OAuth, which Factory does not support yet.")
    if response.status_code != 200:
        raise Unavailable("Context7 did not issue an API key. Try again.")
    try:
        key = response.json().get("data", {}).get("apiKey")
    except (ValueError, AttributeError):
        key = None
    if not isinstance(key, str) or not key:
        raise Unavailable("Context7 did not issue an API key. Try again.")
    return key
