"""Workspace-scoped Starter credit estimates, with last-good fallback on read failures.

Modal exposes credit deductions, not a remaining monthly grant. These estimates
explicitly assume a $30 Starter allowance and no promotional credits. No state
is persisted and each request inspects Modal; the cache is only an error fallback.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import threading
from typing import Any

from fastapi import APIRouter, HTTPException, Query
import modal
from pydantic import BaseModel, Field

from sandbox.profiles import get_active_profile_name, get_client_for_profile, load_profiles_config

STARTER_ALLOWANCE = Decimal("30")
billing_router = APIRouter(tags=["billing"])
_LOCK = threading.Lock()
_LAST_GOOD: dict[tuple[str, str], "WorkspaceCreditEstimate"] = {}
_PROFILE_WORKSPACES: dict[str, tuple[Any, str]] = {}
_READ_ERROR = "Could not load Modal billing. Check billing access and try Refresh."


class WorkspaceCreditEstimate(BaseModel):
    workspace_name: str | None = None
    profiles: list[str] = Field(default_factory=list)
    cycle_start: str
    cycle_end: str
    allowance_usd: float = 30.0
    estimated_used_usd: float | None = None
    estimated_remaining_usd: float | None = None
    fetched_at: str | None = None
    stale: bool = False
    error: str | None = None


class BillingSummaryResponse(BaseModel):
    cycle_start: str
    cycle_end: str
    workspaces: list[WorkspaceCreditEstimate] = Field(default_factory=list)


def _cycle(now: datetime) -> tuple[str, str]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
    return start.isoformat(), end.isoformat()


def _estimate(summary: Any, start: str, end: str) -> tuple[float | None, float | None, str | None]:
    if summary.start.isoformat() != start or summary.end.isoformat() != end:
        return None, None, "Modal returned a different billing period. Try Refresh."
    # Do not infer zero from a missing key, or count other allowance adjustments.
    raw = summary.adjustments.get("Credits")
    if isinstance(raw, bool) or not isinstance(raw, (Decimal, int, float, str)):
        return None, None, "Monthly credit deduction is unavailable from Modal."
    try:
        used = -Decimal(str(raw))
        if not used.is_finite() or not Decimal("0") <= used <= STARTER_ALLOWANCE:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        return None, None, "Credit deduction does not match the assumed $30 Starter allowance."
    return float(used), float(STARTER_ALLOWANCE - used), None


def _resolve(profile: str) -> tuple[str, Any, str | None]:
    client = None
    try:
        client = get_client_for_profile(profile)
        workspace = modal.Workspace.from_context(client=client)
        workspace.hydrate()
        name = workspace.name
        if not isinstance(name, str) or not name:
            raise ValueError("Workspace identity unavailable")
        with _LOCK:
            _PROFILE_WORKSPACES[profile] = (client, name)
        return name, workspace, None
    except Exception:
        # A name from different credentials must never select a cached balance.
        with _LOCK:
            previous = _PROFILE_WORKSPACES.get(profile)
        name = previous[1] if previous is not None and previous[0] is client and client is not None else ""
        return name, None, _READ_ERROR


def _fetch_workspace(
    name: str,
    candidates: list[tuple[str, Any, str | None]],
    start: str,
    end: str,
) -> WorkspaceCreditEstimate:
    profiles = [profile for profile, _, _ in candidates]
    base = WorkspaceCreditEstimate(workspace_name=name, profiles=profiles, cycle_start=start, cycle_end=end)
    key = (name, start)
    for _, workspace, _ in candidates:
        if workspace is None:
            continue
        try:
            summary = workspace.billing.summary(start[:7])
            used, remaining, error = _estimate(summary, start, end)
            entry = base.model_copy(update={
                "estimated_used_usd": used,
                "estimated_remaining_usd": remaining,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "error": error,
            })
            with _LOCK:
                if error is None:
                    _LAST_GOOD[key] = entry
                else:
                    _LAST_GOOD.pop(key, None)
            return entry
        except Exception:
            # Another profile for this workspace may have billing permission.
            continue
    with _LOCK:
        previous = _LAST_GOOD.get(key)
    if previous is not None:
        return previous.model_copy(update={"profiles": profiles, "stale": True, "error": _READ_ERROR})
    return base.model_copy(update={"error": _READ_ERROR})


def get_billing_summary(profile: str | None = None) -> BillingSummaryResponse:
    """Read each distinct workspace once, trying alternate credentials on failure."""
    config = load_profiles_config()
    if profile and profile != "all" and profile not in config:
        raise HTTPException(status_code=400, detail="Unknown Modal Profile")
    names = list(config) if profile == "all" else [profile or get_active_profile_name() or "default"]
    names = names or [get_active_profile_name() or "default"]
    start, end = _cycle(datetime.now(timezone.utc))
    with _LOCK:
        for key in list(_LAST_GOOD):
            if key[1] != start:
                del _LAST_GOOD[key]
    grouped: dict[str, list[tuple[str, Any, str | None]]] = {}
    unresolved = []
    with ThreadPoolExecutor(max_workers=min(6, len(names))) as executor:
        resolved = list(executor.map(_resolve, names))
    for profile_name, (name, workspace, error) in zip(names, resolved):
        if not name:
            unresolved.append(WorkspaceCreditEstimate(
                profiles=[profile_name], cycle_start=start, cycle_end=end, error=error,
            ))
        else:
            grouped.setdefault(name, []).append((profile_name, workspace, error))
    entries = []
    if grouped:
        with ThreadPoolExecutor(max_workers=min(6, len(grouped))) as executor:
            futures = [executor.submit(_fetch_workspace, name, candidates, start, end)
                       for name, candidates in grouped.items()]
            entries = [future.result() for future in futures]
    return BillingSummaryResponse(cycle_start=start, cycle_end=end, workspaces=entries + unresolved)


@billing_router.get("/api/billing/summary", response_model=BillingSummaryResponse)
def api_billing_summary(
    profile: str | None = Query(None, description="Modal Profile, or 'all' for distinct workspaces"),
) -> BillingSummaryResponse:
    return get_billing_summary(profile)
