"""GET /api/providers: the structural manifest of Providers, read by the Factory Dashboard (ADR 0149, decision 4)."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from ._registry import PROVIDERS, Provider, pool_setting_key


class PoolManifest(BaseModel):
    labels: list[str]
    sandbox_labels: list[str]
    refresher_label: str
    prefix_setting_key: str


class ProviderManifest(BaseModel):
    id: str
    title: str
    pool: PoolManifest | None
    quota: bool
    automation: bool
    device_signin: bool


router = APIRouter(tags=["providers"])


def _manifest(row: Provider) -> ProviderManifest:
    pool = None
    if row.pool is not None:
        pool = PoolManifest(labels=list(row.pool.labels), sandbox_labels=list(row.pool.sandbox_labels),
                            refresher_label=row.pool.refresher_label, prefix_setting_key=pool_setting_key(row.id))
    return ProviderManifest(id=row.id, title=row.title, pool=pool,
                            quota=row.quota is not None, automation=row.automation is not None,
                            device_signin=row.device_signin)


@router.get("/api/providers", response_model=list[ProviderManifest])
def list_providers() -> list[ProviderManifest]:
    return [_manifest(row) for row in PROVIDERS]
