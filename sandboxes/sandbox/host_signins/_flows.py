"""Real provider login procedures; transports are injectable for synthetic tests."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from sandbox.codex_login._rpc import CodexRPC, LoginStopped
from sandbox.claude_login._oauth import exchange_code, parse_submitted_code, start_pkce

_CODEX_DEVICE_HOSTS = {"auth.openai.com", "chatgpt.com"}


class LoginFlows:
    def __init__(self, store, codex_rpc=CodexRPC, claude_start=start_pkce, claude_exchange=exchange_code):
        self.store, self.codex_rpc = store, codex_rpc
        self.claude_start, self.claude_exchange = claude_start, claude_exchange

    def start(self, key):
        row = self.store.get(key)
        if not row:
            raise KeyError(key)
        attempt = self.store.begin_attempt(key)
        if row["provider"] == "claude":
            try:
                url, verifier, state = self.claude_start()
            except Exception:
                self._fail(key, attempt["id"])
                raise RuntimeError("Claude login could not start. Retry the login.") from None
            self.store.set_attempt_secret(key, attempt["id"], {"verifier": verifier, "state": state})
            attempt = self.store.update_attempt(key, attempt["id"], status="pending", authorization_url=url, detail="Waiting for Claude authorization code")
        else:
            import threading
            threading.Thread(target=self._codex, args=(key, attempt["id"]), daemon=True).start()
        return attempt

    def _codex(self, key, attempt_id):
        active = lambda: self._live(key, attempt_id)
        try:
            with TemporaryDirectory(prefix="factory-host-codex-") as directory:
                home = Path(directory)
                (home / "config.toml").write_text('cli_auth_credentials_store = "file"\n')
                with self.codex_rpc(home, active) as rpc:
                    device = rpc.request("account/login/start", {"type": "chatgptDeviceCode"})
                    parsed_url = urlsplit(device.get("verificationUrl", ""))
                    if parsed_url.scheme != "https" or parsed_url.hostname not in _CODEX_DEVICE_HOSTS or parsed_url.username or parsed_url.password:
                        raise ValueError("Codex returned an unsupported sign-in URL")
                    self.store.update_attempt(key, attempt_id, status="pending", verification_url=device["verificationUrl"], user_code=device["userCode"], detail="Enter the device code at the verification URL")
                    rpc.wait_login(device["loginId"])
                    account = rpc.request("account/read", {"refreshToken": False}).get("account") or {}
                auth = (home / "auth.json").read_bytes()
                tokens = json.loads(auth).get("tokens", {})
                if not tokens.get("access_token") or not tokens.get("refresh_token"):
                    raise ValueError("Codex did not save a ChatGPT sign-in")
                self.store.publish_login(key, attempt_id, {"auth.json": auth}, account.get("email"))
        except LoginStopped:
            return
        except Exception:
            self._fail(key, attempt_id)

    def complete_claude(self, key, raw_code):
        attempt = self.store.get(key)
        if not attempt or not attempt["attempt"] or attempt["attempt"]["status"] != "pending":
            raise RuntimeError("Claude sign-in is not waiting for a code")
        ident = attempt["attempt"]["id"]
        secret = self.store.attempt_secret(key, ident)
        code = parse_submitted_code(raw_code, secret["state"])
        self.store.claim_code_exchange(key, ident)
        try:
            credentials, config, meta = self.claude_exchange(code, secret["state"], secret["verifier"])
            self.store.publish_login(key, ident, {".credentials.json": credentials, ".claude.json": config}, meta.get("account"))
        except Exception:
            self._fail(key, ident)
            raise ValueError("Claude sign-in could not complete. Retry the login.") from None
        return self.store.get(key)["attempt"]

    def cancel(self, key):
        row = self.store.get(key)
        if not row or not row["attempt"]:
            return None
        return self.store.update_attempt(key, row["attempt"]["id"], status="cancelled", detail="Sign-in cancelled")

    def _live(self, key, ident):
        row = self.store.get(key)
        return bool(row and row["attempt"] and row["attempt"]["id"] == ident and row["attempt"]["status"] in {"starting", "pending"})

    def _fail(self, key, ident):
        try:
            self.store.update_attempt(key, ident, status="failed", detail="Sign-in could not complete. Retry the login.")
        except RuntimeError:
            pass
