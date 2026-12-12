"""The Factory's Tailscale account connection and the Factory Host's node state."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TailscaleCredentials(BaseModel):
    """One scoped OAuth client for the Tailscale API; the secret never leaves the Factory."""

    client_id: str = ""
    client_secret: str = ""
    tailnet: str = "-"
    verified_at: str | None = None
    updated_at: str | None = None


class TailscaleHost(BaseModel):
    """The Factory Host's own Tailscale node, as last read over SSH."""

    installed: bool = False
    connected: bool = False
    id: str | None = None
    hostname: str | None = None
    dns_name: str | None = None
    addresses: list[str] = Field(default_factory=list)
    version: str | None = None
    tailnet: str | None = None
    error: str | None = None
    checked_at: str | None = None


class TailscalePeer(BaseModel):
    """One peer in the Factory Host's tailnet, kept for direct-or-relayed route checks."""

    id: str = ""
    hostname: str = ""
    dns_name: str | None = None
    os: str | None = None
    addresses: list[str] = Field(default_factory=list)
    online: bool = False
    direct: bool = False
    relay: str | None = None
    last_seen: str | None = None


class TailscaleState(BaseModel):
    credentials: TailscaleCredentials = Field(default_factory=TailscaleCredentials)
    host: TailscaleHost = Field(default_factory=TailscaleHost)
    peers: list[TailscalePeer] = Field(default_factory=list)
    scanned_at: str | None = None
    revision: int = 0
