"""Deep sign-in interface: verify-then-save, re-check, remove, and the raw export for launches."""

from . import _state, _usage
from ._models import NO_SUBSCRIPTION, REJECTED, SignIn, now_iso, public_sign_in


class InvalidKey(Exception):
    """The submitted value cannot be an OpenCode API key (message is fixed and safe to return)."""


class SignInService:
    def __init__(self, store=None, fetch=None):
        if store is None:
            from sandbox.apps._store import get_default_store
            store = get_default_store()
        self.store = store
        self._fetch = fetch

    def _verify(self, key: str) -> dict:
        return (self._fetch or _usage.fetch_usage)(key)

    def view(self) -> dict:
        return public_sign_in(_state.read(self.store).sign_in)

    def set_key(self, key: str) -> dict:
        key = (key or "").strip()
        if not 1 <= len(key) <= 512 or not _usage.plausible_key(key):
            raise InvalidKey("Enter an OpenCode Go API key of 1 to 512 printable characters without spaces.")
        # Verify first, outside any database transaction; a failure never touches the saved key.
        self._verify(key)
        at = now_iso()
        def save(state):
            state.sign_in = SignIn(key=key, status="signed_in", checked_at=at, updated_at=at)
            return public_sign_in(state.sign_in)
        return _state.modify(self.store, save)

    def check(self) -> dict:
        saved = _state.read(self.store).sign_in
        if saved is None:
            raise KeyError("No OpenCode sign-in is saved.")
        key = saved.key
        try:
            self._verify(key)
            status, detail = "signed_in", None
        except _usage.KeyRejected:
            status, detail = "sign_in_required", REJECTED
        except _usage.SubscriptionRequired:
            status, detail = "sign_in_required", NO_SUBSCRIPTION
        # Unavailable propagates: a transient failure must not mark the saved key bad.
        at = now_iso()
        def save(state):
            row = state.sign_in
            if row is None:
                raise KeyError("No OpenCode sign-in is saved.")
            if row.key == key:  # A replacement saved during the check keeps its own fresh status.
                row.status, row.detail, row.checked_at, row.updated_at = status, detail, at, at
            return public_sign_in(row)
        return _state.modify(self.store, save)

    def remove(self) -> bool:
        def remove(state):
            removed = state.sign_in is not None
            state.sign_in = None
            return removed
        return _state.modify(self.store, remove)

    def export(self) -> str | None:
        """The raw key for sandbox launches and gates; never returned by a route."""
        row = _state.read(self.store).sign_in
        return row.key if row else None
