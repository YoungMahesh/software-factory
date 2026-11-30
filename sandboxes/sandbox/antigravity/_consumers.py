"""Credential sources shared by host quota and Writing Model operations."""

from contextlib import contextmanager
from datetime import datetime

from . import _state
from ._service import AccountService, _locks, _locks_guard


class HostCredentials:
    def __init__(self, store, account):
        self.service = AccountService(store)
        self.account_id = account.id
        self.instance_id = account.instance_id
        self.display_name = account.name
        self.signed_in = bool(account.credentials) and not account.sign_in_required

    def access_token(self):
        return self.service.credentials(self.account_id).access_token

    @contextmanager
    def runtime(self):
        key = (str(self.service.store.db_path), self.account_id)
        with _locks_guard:
            import threading
            lock = _locks.setdefault(key, threading.RLock())
        with lock:
            credentials = self.service.credentials(self.account_id)
            snapshot = _state.account(_state.read(self.service.store), self.account_id)
            def save(raw):
                token = raw.get("token", {})
                access, refresh = token.get("access_token"), token.get("refresh_token")
                if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
                    raise ValueError("Antigravity did not retain compatible runtime credentials.")
                expiry = datetime.fromisoformat(token["expiry"].replace("Z", "+00:00")).timestamp()
                updated = credentials.model_copy(update={"access_token": access, "refresh_token": refresh, "expires_at": expiry})
                self.service._save_refresh(snapshot, updated, None)
            yield credentials, save


def profiles(store=None):
    service = AccountService(store)
    return [(row.quota_key, HostCredentials(service.store, row)) for row in service.accounts() if row.credentials]
