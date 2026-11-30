"""Claude's part of a Login Attempt hold: OAuth code flow completed by the operator in the dashboard."""

from sandbox.claude_profiles import AUTH_FILE, CONFIG_FILE
from sandbox.profile_pool import LOGIN_PREFIX, PENDING, LoginHold

from ._models import Attempt
from ._oauth import start_pkce


class ClaudeLogin(LoginHold):
    expires = PENDING | {"saving"}

    @classmethod
    def new_attempt(cls, row, **base):
        url, verifier, state = start_pkce()
        row.pkce_verifier, row.pkce_state = verifier, state
        return Attempt(**base, authorization_url=url)

    @classmethod
    def scrub(cls, row):
        if row.attempt:
            row.attempt.authorization_url = None
        row.pkce_verifier = row.pkce_state = None

    def _lease(self) -> str:
        return LOGIN_PREFIX + self.attempt_id

    def pkce(self) -> dict:
        """The PKCE state a submitted code must match; only while the attempt is still waiting for it."""
        with self._attempt() as (key, row):
            if row.attempt.status not in PENDING or row.lease != self._lease():
                raise self._stale()
            return {"verifier": row.pkce_verifier, "state": row.pkce_state, "key": key, "label": self.label}

    def claim_complete(self) -> dict:
        """Takes the code exchange for this request alone; a second submission is refused."""
        with self._slot() as (slot, _):
            self._current_slot(slot)
            row = slot.row
            if row.attempt.status not in PENDING or row.lease != self._lease():
                raise self._stale()
            row.attempt.status = "saving"
            self.pool._save(slot.key, row)
            return {"verifier": row.pkce_verifier, "state": row.pkce_state, "key": slot.key, "label": self.label}

    def fail(self) -> dict:
        with self._attempt() as (key, row):
            if row.attempt.status not in (PENDING | {"saving"}):
                raise self._stale()
            self._close_and_release(key, row, "failed", "Claude sign-in could not complete. Retry the login.")
            return row.attempt.model_dump(mode="json")

    def publish(self, credentials: bytes, config: bytes, account: str | None = None) -> dict:
        """Saves the signed-in credentials and configuration. The returned attempt says whether the save was confirmed."""
        with self._slot() as (slot, _):
            self._current_slot(slot)
            row = slot.row
            if row.attempt.status != "saving" or row.lease != self._lease():
                raise self._stale()
            if slot.profile.state != "available":
                raise ValueError("Claude profile ownership changed during login")
            self._publish(slot, {AUTH_FILE: credentials, CONFIG_FILE: config}, account, saving=False)
            return row.attempt.model_dump(mode="json")


LOGIN_HOLD = ClaudeLogin
