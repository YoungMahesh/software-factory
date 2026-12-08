"""A scripted Context7 server and isolated host state; nothing here reaches the network."""

import httpx
import pytest

from sandbox.apps._store import FactoryStateStore
from sandbox.context7_login._service import Context7LoginService


class FakeContext7:
    def __init__(self):
        self.registrations = 0
        self.token = "pending"
        self.key_status = 200

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/oauth/register":
            self.registrations += 1
            return httpx.Response(201, json={"client_id": f"client-{self.registrations}"})
        if path == "/api/oauth/device/code":
            return httpx.Response(200, json={
                "device_code": "device-secret", "user_code": "ABCD-EFGH",
                "verification_uri": "https://context7.com/oauth/device",
                "verification_uri_complete": "https://context7.com/oauth/device?user_code=ABCD-EFGH",
                "expires_in": 600, "interval": 5,
            })
        if path == "/api/oauth/device/token":
            if self.token == "approved":
                return httpx.Response(200, json={"access_token": "access-secret"})
            if self.token == "denied":
                return httpx.Response(400, json={"error": "access_denied"})
            if self.token == "expired":
                return httpx.Response(400, json={"error": "expired_token"})
            return httpx.Response(400, json={"error": "authorization_pending"})
        if path == "/api/dashboard/api-keys":
            if self.key_status != 200:
                return httpx.Response(self.key_status, json={"error": "refused"})
            return httpx.Response(200, json={"data": {"apiKey": "ctx7sk-test"}})
        return httpx.Response(404)


@pytest.fixture
def fake():
    return FakeContext7()


@pytest.fixture
def service(tmp_path, fake):
    return Context7LoginService(FactoryStateStore(tmp_path), transport=httpx.MockTransport(fake.handler))
