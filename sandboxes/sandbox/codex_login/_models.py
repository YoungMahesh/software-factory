"""Durable Codex login metadata; provider credentials never belong in these records."""

from sandbox.profile_pool import AttemptBase, AttemptIndex, PoolView, ProfileView, RecordBase, Scope, now


class Attempt(AttemptBase):
    verification_url: str | None = None
    user_code: str | None = None


class Record(RecordBase):
    attempt: Attempt | None = None


__all__ = ["Attempt", "AttemptIndex", "PoolView", "ProfileView", "Record", "Scope", "now"]
