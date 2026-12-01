"""Signed, expiring status credentials that let a sandbox read its own Profile Pool without operator access."""

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlsplit


def status_token(endpoint, path, secret, profile, ttl, provider):
    if not secret or urlsplit(endpoint).scheme != "https" or not urlsplit(endpoint).netloc:
        return {}
    payload = base64.urlsafe_b64encode(json.dumps([profile, int(time.time()) + ttl]).encode())
    sig = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return {f"{provider.upper()}_STATUS_URL": endpoint.rstrip("/") + path,
            f"{provider.upper()}_STATUS_TOKEN": f"{payload.decode()}.{sig}"}


def decode_status_token(token, secret, provider):
    try:
        payload, signature = token.split(".", 1)
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(signature.encode(), expected.encode()):
            raise ValueError
        # Tokens are [profile, expiry]; sandboxes launched earlier carry [profile, testing, expiry] and still decode.
        claims = json.loads(base64.urlsafe_b64decode(payload))
        if len(claims) not in (2, 3):
            raise ValueError
        profile, expires = claims[0], claims[-1]
        if expires < time.time():
            raise ValueError
        return profile
    except Exception:
        raise ValueError(f"Invalid or expired {provider} status token") from None
