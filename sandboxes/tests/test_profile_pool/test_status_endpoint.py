"""The credential-free status endpoint each sandbox reads with its signed, expiring token."""

import base64
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from sandbox import claude_profiles, codex_profiles
from sandbox.web import create_app

PROVIDERS = {
    "codex": (codex_profiles, "profiles", "CODEX_PROFILE_VOLUME_PREFIX", "CODEX_STATUS_SECRET", "CODEX_STATUS_TOKEN"),
    "claude": (claude_profiles, "claude-profiles", "CLAUDE_PROFILE_VOLUME_PREFIX", "CLAUDE_STATUS_SECRET", "CLAUDE_STATUS_TOKEN"),
}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_profile_status_uses_signed_scope(monkeypatch, provider):
    module, prefix, prefix_env, secret_env, token_key = PROVIDERS[provider]
    monkeypatch.setenv(prefix_env, prefix)
    monkeypatch.setenv(secret_env, "test-signing-key")
    settings = module.ADAPTER.status_access("https://factory.example", "test-signing-key", None, 60)
    assert settings[f"{provider.upper()}_STATUS_URL"] == f"https://factory.example/api/{provider}/profiles"
    assert module.decode_status_access(settings[token_key], "test-signing-key") is None
    result = [{"profile": "A", "saved_login": True, "state": "available", "sandbox": None, "role": "sandbox"}]
    with patch.object(module, "list_profiles", return_value=[SimpleNamespace(status=lambda: result[0])]) as read:
        with TestClient(create_app()) as client:
            assert client.get(module.STATUS_PATH).status_code == 401
            response = client.get(module.STATUS_PATH, headers={"Authorization": f"Bearer {settings[token_key]}"})
    assert response.json() == result
    read.assert_called_once_with(prefix, None)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_status_tokens_are_signed_and_expire(provider):
    module = PROVIDERS[provider][0]
    assert module.ADAPTER.status_access("http://insecure.example", "secret", None, 60) == {}
    assert module.ADAPTER.status_access("https://factory.example", "", None, 60) == {}
    token = module.ADAPTER.status_access("https://factory.example", "secret", "one", -1)[f"{provider.upper()}_STATUS_TOKEN"]
    with pytest.raises(ValueError, match="Invalid or expired"):
        module.decode_status_access(token, "secret")
    with pytest.raises(ValueError, match="Invalid or expired"):
        module.decode_status_access("not-a-token", "secret")


def signed(claims, secret="secret"):
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode())
    return f"{payload.decode()}.{hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()}"


@pytest.mark.parametrize("provider", PROVIDERS)
def test_new_status_tokens_carry_only_the_profile_and_expiry(provider):
    module = PROVIDERS[provider][0]
    token = module.ADAPTER.status_access("https://factory.example", "secret", "one", 60)[f"{provider.upper()}_STATUS_TOKEN"]
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[0]))
    assert len(claims) == 2 and claims[0] == "one"
    assert module.decode_status_access(token, "secret") == "one"


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("testing", [False, True])
def test_legacy_status_tokens_with_a_testing_element_still_decode(provider, testing):
    module = PROVIDERS[provider][0]
    expires = int(time.time()) + 60
    assert module.decode_status_access(signed(["one", testing, expires]), "secret") == "one"
    with pytest.raises(ValueError, match="Invalid or expired"):
        module.decode_status_access(signed(["one", testing, int(time.time()) - 1]), "secret")
    with pytest.raises(ValueError, match="Invalid or expired"):
        module.decode_status_access(signed(["one", expires, expires, expires]), "secret")
