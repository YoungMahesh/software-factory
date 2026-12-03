"""The Provider Registry: the facts about each Factory Provider, declared once (ADR 0149)."""

from ._registry import (
    PROVIDERS, QUOTA_KINDS, Automation, Provider, get, host_signin_files, ids, pool_adapters, pool_ids,
    pool_setting_key, titles, with_automation, with_pool, with_quota,
)
from ._routes import router

__all__ = [
    "Automation", "PROVIDERS", "Provider", "QUOTA_KINDS", "get", "host_signin_files", "ids", "pool_adapters",
    "pool_ids", "pool_setting_key", "router", "titles", "with_automation", "with_pool", "with_quota",
]
