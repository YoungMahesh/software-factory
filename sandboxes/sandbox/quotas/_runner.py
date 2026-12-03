"""Quota policy orchestration; provider work stays outside the state authority."""

from contextlib import nullcontext
from datetime import timedelta
from functools import partial
import logging
from time import sleep

from sandbox.providers import QUOTA_KINDS, with_quota

from . import _antigravity, _claude, _codex, _opencode
from ._models import ProfileResult, QuotaError, Run, ping_skip_reason, utc_now

logger = logging.getLogger(__name__)

RESET_RECHECK_DELAYS = (15, 30, 60, 120)
RECHECK_RUN_BUDGET = timedelta(minutes=9)


def _observe(account, row):
    row.quota = account.fetch_numbers()
    row.checked_at = utc_now()
    if row.quota.five_hour.reset_at is not None:
        row.reset_pending = False


def _observe_ping(store, run, account, row):
    row.reset_pending = True
    _observe(account, row)
    store.record_quota_observation(run.id, row)
    for delay in RESET_RECHECK_DELAYS:
        # Keep follow-up reads below the worker/claim budget, even with several profiles.
        if not row.reset_pending or utc_now() + timedelta(seconds=delay + 60) >= run.started_at + RECHECK_RUN_BUDGET:
            break
        sleep(delay)
        _observe(account, row)
        store.record_quota_observation(run.id, row)


def _no_ping_reason(run, policy, provider, quota):
    """Why this row may not ping, or None when it may. Manual runs bypass only the no-ping period."""
    if run.source == "check":
        return "check_only"
    if not policy.ping_allowed(provider):
        return "ping_disabled"
    if run.source == "cron" and policy.no_ping.contains(utc_now()):
        return "no_ping_period"
    return ping_skip_reason(quota)


def _check_profile(store, run, provider, name, open_profile, display_name=None):
    row = ProfileResult(provider=provider, profile=name, display_name=display_name)
    try:
        state = store.get_quota_state()
        previous = next((p for p in state.profiles if (p.provider, p.profile) == (provider, name)), None)
        if previous:
            row.reset_pending = previous.reset_pending
        with open_profile() as account:
            _observe(account, row)
            reason = _no_ping_reason(run, state.policy, provider, row.quota)
            if reason:
                row.action = reason
            elif not store.reserve_quota_ping(run.id, provider, name):
                row.action = "recent_ping_attempt_or_paused"
            else:
                account.ping()
                row.last_ping_at = utc_now()
                row.action = "pinged"
                _observe_ping(store, run, account, row)
    except Exception as exc:
        row.action = "error"
        row.quota = None  # Never display stale/guessed numbers as a current observation.
        row.error = str(exc) if isinstance(exc, QuotaError) else f"Quota operation failed ({type(exc).__name__})"
    return row


def _antigravity_accounts(store, run: Run) -> None:
    try:
        accounts = _antigravity.configured_profiles(store)
    except QuotaError as exc:
        accounts = []
        run.profiles.append(ProfileResult(provider="antigravity", profile="Configuration",
                                           action="error", error=str(exc)))
    for name, token in accounts:
        run.profiles.append(_check_profile(store, run, "antigravity", name,
            lambda token=token: nullcontext(_antigravity.AntigravityProfile(token)),
            display_name=getattr(token, "display_name", name)))


def _pool_b(store, run: Run, provider: str, module) -> None:
    """The reserved Sign-in B of a Provider's Profile Pool, when that pool is configured."""
    pool = store.profile_pool(provider)
    if pool.configured:
        run.profiles.append(_check_profile(store, run, provider, "B", lambda: module.open_profile(store)))
    else:
        logger.info("Quota Refresher skipped %s B: %s is not configured", pool.adapter.title, pool.adapter.prefix_env)


def _opencode_signin(store, run: Run) -> None:
    if _opencode.signed_in(store):
        run.profiles.append(_check_profile(store, run, "opencode", "Sign-in", lambda: _opencode.open_profile(store)))
    else:
        logger.info("Quota Refresher skipped OpenCode: no OpenCode Sign-in is saved")


# The only Provider-specific code left in the refresher: how each Provider's quota kind opens its accounts.
_OPENERS = {
    "antigravity": _antigravity_accounts,
    "codex": partial(_pool_b, provider="codex", module=_codex),
    "claude": partial(_pool_b, provider="claude", module=_claude),
    "opencode": _opencode_signin,
}


def execute_refresh(store, run: Run):
    try:
        state = store.get_quota_state()
        if not state.active_run or state.active_run.id != run.id:
            return state
        for kind in QUOTA_KINDS:
            for entry in with_quota(kind):
                _OPENERS[entry.id](store, run)
        errors = sum(row.error is not None for row in run.profiles)
        run.status = "error" if errors == len(run.profiles) else "partial" if errors else "ok"
        if not run.profiles:
            run.error = "No quota profiles are configured"
    except Exception as exc:
        run.status = "error"
        run.error = f"Quota refresher failed ({type(exc).__name__})"
    run.finished_at = utc_now()
    return store.finish_quota_run(run)
