"""Signed, expiring status credentials that let a sandbox read its own Profile Pool without operator access."""

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlsplit


def status_token(endpoint, path, secret, profile, testing, ttl, provider):
    if not secret or urlsplit(endpoint).scheme != "https" or not urlsplit(endpoint).netloc:
        return {}
    payload = base64.urlsafe_b64encode(json.dumps([profile, testing, int(time.time()) + ttl]).encode())
    sig = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return {f"{provider.upper()}_STATUS_URL": endpoint.rstrip("/") + path,
            f"{provider.upper()}_STATUS_TOKEN": f"{payload.decode()}.{sig}"}


def decode_status_token(token, secret, provider):
    try:
        payload, signature = token.split(".", 1)
        expected = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(signature.encode(), expected.encode()):
            raise ValueError
        profile, testing, expires = json.loads(base64.urlsafe_b64decode(payload))
        if expires < time.time():
            raise ValueError
        return profile, testing
    except Exception:
        raise ValueError(f"Invalid or expired {provider} status token") from None
