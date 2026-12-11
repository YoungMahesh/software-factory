"""Signed, expiring Bearer credentials scoping each sandbox to its own T3 usage writer identity."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from typing import Callable, Mapping
from urllib.parse import urlsplit
import urllib.error
import urllib.request

from sandbox.config import TIMEOUT_SECS, resolve_factory_endpoint
from sandbox.host_config._launch import on_factory_host
from sandbox.host_config._service import HostConfig

WRITER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
DEFAULT_USAGE_TTL_SECS = TIMEOUT_SECS
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def validate_writer_id(writer_id: str) -> str:
    """Validates and normalizes a sandbox T3 usage writer identifier."""
    candidate = (writer_id or "").strip()
    if not WRITER_ID_RE.fullmatch(candidate):
        raise ValueError(
            f"Invalid T3 usage writer_id {writer_id!r}: must match {WRITER_ID_RE.pattern}"
        )
    return candidate


def make_writer_id(sandbox_name: str | None = None) -> str:
    """Generates a writer ID that is unique across all Modal workspaces and snapshots."""
    raw = (sandbox_name or "sandbox").strip()
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", raw).strip("-_")[:40] or "sandbox"
    return f"{slug}-{secrets.token_hex(6)}"


def t3_usage_secret(extra: Mapping[str, str | None] | None = None) -> str:
    """Returns the HMAC signing secret for T3 usage tokens."""
    if on_factory_host():
        return (HostConfig().resolve("t3_usage_secret") or "").strip()
    if extra and (extra.get("T3_USAGE_SECRET") or "").strip():
        return str(extra["T3_USAGE_SECRET"]).strip()
    return (os.environ.get("T3_USAGE_SECRET") or "").strip()


def _usable_endpoint(endpoint: str) -> str | None:
    raw = (endpoint or "").strip().rstrip("/")
    parsed = urlsplit(raw)
    if not parsed.netloc:
        return None
    if parsed.scheme == "https":
        return raw
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in _LOOPBACK_HOSTS:
        return raw
    return None


def usage_token(
    endpoint: str,
    secret: str,
    writer_id: str,
    ttl: int = DEFAULT_USAGE_TTL_SECS,
) -> dict[str, str]:
    """Builds `{T3_USAGE_URL, T3_USAGE_TOKEN, T3_USAGE_WRITER_ID}` for one sandbox launch."""
    clean_endpoint = _usable_endpoint(endpoint)
    if not secret or not clean_endpoint:
        return {}
    clean_writer = validate_writer_id(writer_id)
    payload = base64.urlsafe_b64encode(
        json.dumps([clean_writer, int(time.time()) + int(ttl)]).encode("utf-8")
    )
    signature = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return {
        "T3_USAGE_URL": f"{clean_endpoint}/api/t3-usage",
        "T3_USAGE_TOKEN": f"{payload.decode('ascii')}.{signature}",
        "T3_USAGE_WRITER_ID": clean_writer,
    }


def decode_usage_token(token: str, secret: str) -> str:
    """Verifies a T3 usage Bearer token and returns its scoped `writer_id`."""
    try:
        payload_part, signature = (token or "").split(".", 1)
        expected = hmac.new(
            secret.encode("utf-8"), payload_part.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not secret or not hmac.compare_digest(
            signature.encode("ascii"), expected.encode("ascii")
        ):
            raise ValueError
        claims = json.loads(base64.urlsafe_b64decode(payload_part))
        if not isinstance(claims, list) or len(claims) != 2:
            raise ValueError
        writer_id, expires = claims
        if not isinstance(expires, (int, float)) or expires < time.time():
            raise ValueError
        return validate_writer_id(str(writer_id))
    except Exception:
        raise ValueError("Invalid or expired T3 usage token") from None


def mint_launch_usage_env(
    config: Mapping[str, str | None],
    sandbox_name: str,
    emit_log: Callable[[str], None] | None = None,
) -> dict[str, str]:
    """Issues writer-scoped T3 usage sync credentials for one sandbox launch, testing launches included."""
    endpoint = _usable_endpoint(resolve_factory_endpoint(config) or "")
    if not endpoint:
        return {}
    writer_id = make_writer_id(sandbox_name)
    secret = t3_usage_secret(config)
    if secret:
        return usage_token(endpoint, secret, writer_id)

    user = (config.get("WEB_UI_USERNAME") or "").strip()
    passwd = (config.get("WEB_UI_PASSWORD") or "").strip()
    if not user or not passwd:
        return {}
    try:
        auth = base64.b64encode(f"{user}:{passwd}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            f"{endpoint}/api/t3-usage/tokens",
            data=json.dumps(
                {"writer_id": writer_id, "sandbox_name": sandbox_name, "endpoint": endpoint}
            ).encode("utf-8"),
            headers={
                "Authorization": f"Basic {auth}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if all(data.get(k) for k in ("T3_USAGE_URL", "T3_USAGE_TOKEN", "T3_USAGE_WRITER_ID")):
            return {
                "T3_USAGE_URL": str(data["T3_USAGE_URL"]),
                "T3_USAGE_TOKEN": str(data["T3_USAGE_TOKEN"]),
                "T3_USAGE_WRITER_ID": str(data["T3_USAGE_WRITER_ID"]),
            }
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError) as exc:
        if emit_log is not None:
            emit_log(f"⚠️ Could not mint T3 usage sync token from {endpoint}: {exc}")
    return {}
