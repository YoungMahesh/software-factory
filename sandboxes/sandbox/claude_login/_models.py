"""Durable Claude login state; PKCE secrets remain only in Record."""

from sandbox.profile_pool import AttemptBase, AttemptIndex, PoolView, ProfileView, RecordBase, Scope, now


class Attempt(AttemptBase):
    authorization_url: str | None = None


class Record(RecordBase):
    attempt: Attempt | None = None
    pkce_verifier: str | None = None
    pkce_state: str | None = None


__all__ = ["Attempt", "AttemptIndex", "PoolView", "ProfileView", "Record", "Scope", "now"]
