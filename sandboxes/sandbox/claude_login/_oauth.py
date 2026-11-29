"""Claude Code OAuth PKCE, token exchange, and credential refresh helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

import httpx

CLAUDE_AI_AUTHORIZE_URL = "https://claude.com/cai/oauth/authorize"
TOKEN_URL = "https://platform.claude.com/v1/oauth/token"
MANUAL_REDIRECT_URL = "https://platform.claude.com/oauth/code/callback"
PROFILE_URL = "https://api.anthropic.com/api/oauth/profile"
CLIENT_ID = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"
SCOPES = "org:create_api_key user:profile user:inference user:sessions:claude_code"


def _oauth_endpoints() -> tuple[str, str, str, str]:
    custom = os.environ.get("CLAUDE_CODE_CUSTOM_OAUTH_URL", "").strip().rstrip("/")
    client_id = os.environ.get("CLAUDE_CODE_OAUTH_CLIENT_ID", "").strip() or CLIENT_ID
    if not custom:
        return CLAUDE_AI_AUTHORIZE_URL, TOKEN_URL, MANUAL_REDIRECT_URL, client_id
    parsed = urlsplit(custom)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Unsupported Claude OAuth URL")
    base = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    return (
        f"{base}/oauth/authorize",
        f"{base}/v1/oauth/token",
        f"{base}/oauth/code/callback",
        client_id,
    )


def start_pkce() -> tuple[str, str, str]:
    """Generates PKCE verifier/state and Anthropic manual-code authorize URL."""
    authorize_url, _, redirect_uri, client_id = _oauth_endpoints()
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {
        "code": "true",
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": SCOPES,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    return f"{authorize_url}?{urlencode(params)}", verifier, state


def parse_submitted_code(raw: str, expected_state: str) -> str:
    """Extracts authorization code from code#state or a callback URL with matching state."""
    value = raw.strip()
    if not value:
        raise ValueError("Paste the authorization code")
    if "#" in value:
        code, state = value.split("#", 1)
        if not code or not state or not secrets.compare_digest(state, expected_state):
            raise ValueError("Authorization code state does not match")
        return code
    parsed = urlsplit(value)
    if parsed.scheme and parsed.netloc:
        query = parse_qs(parsed.query)
        code = query.get("code", [""])[0]
        state = query.get("state", [""])[0]
        if not code or not state or not secrets.compare_digest(state, expected_state):
            raise ValueError("Authorization code state does not match")
        return code
    raise ValueError("Paste the authorization code together with its state")


def _safe_json(response: httpx.Response) -> dict:
    try:
        payload = response.json()
    except Exception:
        raise ValueError("Claude OAuth request failed") from None
    if not response.is_success or not isinstance(payload, dict):
        raise ValueError("Claude OAuth request failed")
    return payload


def _normalize_oauth_account(token: dict, profile: dict) -> dict:
    raw_account = token.get("account") or profile.get("account") or {}
    if not isinstance(raw_account, dict):
        raw_account = {"emailAddress": str(raw_account)}
    raw_org = token.get("organization") or profile.get("organization") or {}
    if not isinstance(raw_org, dict):
        raw_org = {}
    account_uuid = raw_account.get("accountUuid") or raw_account.get("uuid")
    email = raw_account.get("emailAddress") or raw_account.get("email") or profile.get("email")
    org_uuid = raw_account.get("organizationUuid") or raw_org.get("uuid")
    display_name = raw_account.get("displayName") or raw_account.get("full_name") or raw_account.get("name")
    normalized = {
        k: v
        for k, v in {
            "accountUuid": account_uuid,
            "emailAddress": email,
            "organizationUuid": org_uuid,
            "displayName": display_name,
        }.items()
        if isinstance(v, str) and v
    }
    return normalized


def exchange_code(code: str, state: str, code_verifier: str) -> tuple[bytes, bytes, dict]:
    """Exchanges code + PKCE verifier at Anthropic and builds .credentials.json + .claude.json."""
    _, token_url, redirect_uri, client_id = _oauth_endpoints()
    try:
        response = httpx.post(
            token_url,
            json={
                "grant_type": "authorization_code",
                "code": code,
                "state": state,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
            timeout=30,
        )
        token = _safe_json(response)
        access, refresh = token.get("access_token"), token.get("refresh_token")
        if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
            raise ValueError("Claude OAuth response is incomplete")
        profile: dict = {}
        if not token.get("account") or not token.get("subscription_type"):
            try:
                info = httpx.get(
                    PROFILE_URL,
                    headers={
                        "Authorization": f"Bearer {access}",
                        "anthropic-beta": "oauth-2025-04-20",
                    },
                    timeout=20,
                )
                if info.is_success and isinstance(info.json(), dict):
                    profile = info.json()
            except Exception:
                profile = {}
        oauth_account = _normalize_oauth_account(token, profile)
        expires_in = token.get("expires_in", 28800)
        expires_ms = int(time.time() * 1000 + float(expires_in) * 1000)
        scopes = token.get("scope", SCOPES)
        credentials = {
            "claudeAiOauth": {
                "accessToken": access,
                "refreshToken": refresh,
                "expiresAt": expires_ms,
                "scopes": scopes.split() if isinstance(scopes, str) else scopes,
                "subscriptionType": token.get("subscription_type") or profile.get("subscription_type"),
                "rateLimitTier": token.get("rate_limit_tier") or profile.get("rate_limit_tier"),
            }
        }
        config = {"hasCompletedOnboarding": True, "oauthAccount": oauth_account}
        cred_bytes = json.dumps(credentials).encode()
        config_bytes = json.dumps(config).encode()
        if shutil.which("claude"):
            with tempfile.TemporaryDirectory(prefix="factory-claude-verify-") as tmpdir:
                home = Path(tmpdir)
                cred_path = home / ".credentials.json"
                cfg_path = home / ".claude.json"
                cred_path.write_bytes(cred_bytes)
                cred_path.chmod(0o600)
                cfg_path.write_bytes(config_bytes)
                cfg_path.chmod(0o600)
                result = subprocess.run(
                    ["claude", "auth", "status"],
                    env={
                        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
                        "HOME": str(home),
                        "CLAUDE_CONFIG_DIR": str(home),
                    },
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
                if result.returncode:
                    raise ValueError("Claude credentials could not be verified")
        return cred_bytes, config_bytes, {"account": oauth_account.get("emailAddress")}
    except ValueError:
        raise
    except Exception:
        raise ValueError("Claude OAuth exchange failed") from None


def refresh_credentials(creds_bytes: bytes) -> bytes:
    """Refreshes a .credentials.json payload using its OAuth refreshToken."""
    _, token_url, _, client_id = _oauth_endpoints()
    try:
        creds = dict(json.loads(creds_bytes).get("claudeAiOauth", {}))
        refresh = creds.get("refreshToken")
        if not isinstance(refresh, str) or not refresh:
            raise ValueError("Missing refresh token")
        response = httpx.post(
            token_url,
            json={
                "grant_type": "refresh_token",
                "refresh_token": refresh,
                "client_id": client_id,
            },
            timeout=30,
        )
        token = _safe_json(response)
        access = token.get("access_token")
        if not isinstance(access, str) or not access:
            raise ValueError("Claude OAuth response is incomplete")
        new_refresh = token.get("refresh_token") or refresh
        expires_in = token.get("expires_in", 28800)
        creds.update(
            accessToken=access,
            refreshToken=new_refresh,
            expiresAt=int(time.time() * 1000 + float(expires_in) * 1000),
        )
        return json.dumps({"claudeAiOauth": creds}).encode()
    except ValueError:
        raise
    except Exception:
        raise ValueError("Claude credential refresh failed") from None
