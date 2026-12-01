"""Durable Profile Pool records shared by Codex and Claude; provider credentials never belong in these records."""

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

PENDING = frozenset({"starting", "pending"})
LOGIN_PREFIX = "login:"
QUOTA_PREFIX = "quota:"


def now() -> datetime:
    return datetime.now(timezone.utc)


class Scope(BaseModel):
    profile: str | None = None


class SandboxProfilePreview(BaseModel):
    """A non-reserving launch selection. Fingerprint contains no credential material."""

    configured: bool
    label: Literal["A", "C"] | None = None
    saved_login: bool = False
    account: str | None = None
    fingerprint: str


class SandboxProfilesPreview(BaseModel):
    codex: SandboxProfilePreview
    claude: SandboxProfilePreview


class AttemptBase(BaseModel):
    """Fields every provider's Login Attempt carries; providers add their own sign-in payload."""

    id: str
    status: Literal["starting", "pending", "saving", "succeeded", "cancelled", "expired", "failed", "unknown"] = "starting"
    started_at: datetime
    expires_at: datetime
    finished_at: datetime | None = None
    error: str | None = None
    worker_started: bool = False


class RecordBase(BaseModel):
    """One Profile's time-limited hold (login or Quota Refresher) and any credential write still in doubt."""

    lease: str | None = None
    lease_until: datetime | None = None
    account: str | None = None
    last_login_at: datetime | None = None
    publication_kind: Literal["login", "quota"] | None = None
    publication_digest: str | None = None
    publication_account: str | None = None


class ProfileView(BaseModel):
    profile: str
    role: str
    saved_login: bool
    state: str
    owner: str | None
    account: str | None
    last_login_at: datetime | None
    attempt: dict[str, Any] | None
    clearable_at: datetime | None = None


class PoolView(BaseModel):
    modal_profile: str | None
    environment: str
    volume_prefix: str
    # True in a Local Factory, where in-sandbox pool status has no public HTTPS endpoint to call (ADR 0131, decision 6).
    local_factory: bool = False
    profiles: list[ProfileView] = Field(default_factory=list)


class AttemptIndex(BaseModel):
    record_key: str
    scope: dict
    label: str
