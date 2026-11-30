"""Codex's part of a Login Attempt hold: device-code sign-in handed to a background worker."""

import json
from urllib.parse import urlsplit

from sandbox.codex_profiles import AUTH_FILE
from sandbox.profile_pool import LoginHold

from ._models import Attempt

DEVICE_HOSTS = {"auth.openai.com", "chatgpt.com"}


class CodexLogin(LoginHold):
    dispatches = True

    @classmethod
    def new_attempt(cls, row, **base):
        return Attempt(**base)

    @classmethod
    def scrub(cls, row):
        if row.attempt:
            row.attempt.verification_url = row.attempt.user_code = None

    def worker_claim(self) -> bool:
        """True exactly once per attempt: the worker that gets it runs the sign-in."""
        with self._attempt() as (key, row):
            if not self._live(row) or row.attempt.worker_started:
                return False
            row.attempt.worker_started = True
            self.pool._save(key, row)
            return True

    def device(self, verification_url: str, user_code: str) -> bool:
        """Shows the operator the device code. False when the attempt is no longer live."""
        with self._attempt() as (key, row):
            if not self._live(row):
                return False
            url = urlsplit(verification_url)
            if url.scheme != "https" or url.hostname not in DEVICE_HOSTS or url.username or url.password:
                raise ValueError("Codex returned an unsupported sign-in URL")
            row.attempt.status = "pending"
            row.attempt.verification_url, row.attempt.user_code = verification_url, user_code
            self.pool._save(key, row)
            return True

    def fail(self) -> bool:
        with self._attempt() as (key, row):
            if not self._live(row):
                return False
            self._close_and_release(key, row, "failed", "Sign-in could not complete. Check device-code login is enabled, then retry.")
            return True

    def publish(self, auth: bytes, account: str | None = None) -> bool:
        """Saves the signed-in credentials. False when the attempt was fenced or the save could not be confirmed."""
        with self._slot() as (slot, _):
            if slot.profile.state != "available":
                raise ValueError("Codex profile ownership changed during login")
            self._current_slot(slot)
            if not self._live(slot.row):
                return False
            tokens = json.loads(auth).get("tokens", {})
            if not tokens.get("access_token") or not tokens.get("refresh_token"):
                raise ValueError("Codex did not save a ChatGPT sign-in")
            return self._publish(slot, {AUTH_FILE: auth}, account, saving=True)


LOGIN_HOLD = CodexLogin
