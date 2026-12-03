"""Reservation API consumed by host automation workers."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass


class HostSignIns:
    def __init__(self, store):
        self.store = store

    def list(self):
        return self.store.list()

    def get(self, sign_in_id):
        return self.store.get(sign_in_id)

    def create(self, provider: str, name: str) -> dict:
        return self.store.create(provider, name)

    def remove(self, sign_in_id: str) -> bool:
        return self.store.remove(sign_in_id)

    @contextmanager
    def reserve(self, sign_in_id, owner, ttl_seconds=300):
        token, data, ready, reattached = self.store.credentials(sign_in_id, ttl_seconds, str(owner))
        if not ready:
            self.store.release(sign_in_id, token)
            raise RuntimeError("Sign-in is not ready")
        entry = self.store.get(sign_in_id)
        files = {name: value.encode("utf-8") for name, value in data.items()}
        lease = _Lease(self.store, sign_in_id, token, entry["provider"], str(owner), files, ttl_seconds, reattached)
        try:
            yield lease
        finally:
            if lease.release_allowed:
                self.store.release(sign_in_id, token)


@dataclass
class _Lease:
    store: object
    sign_in_id: str
    token: str
    provider: str
    owner: str
    files: dict[str, bytes]
    ttl_seconds: int
    reattached: bool = False
    release_allowed: bool = True

    def save(self, files):
        expected = {"codex": {"auth.json"}, "claude": {".credentials.json", ".claude.json"}}[self.provider]
        if set(files) != expected or not all(isinstance(value, bytes) for value in files.values()):
            raise ValueError("Credential files do not match provider")
        self.store.save_reserved(self.sign_in_id, self.token, files, self.ttl_seconds)
        self.files = dict(files)
