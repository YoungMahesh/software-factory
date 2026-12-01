"""Shared handling for a claimed run whose background worker could not start."""

from ._models import Run, utc_now

UNDISPATCHED_ERROR = "Quota refresher worker could not be dispatched"


def abandon_undispatched_run(store, run: Run) -> str:
    """Record the run as failed so it releases its claim; return the credential-safe error."""
    run.status, run.finished_at, run.error = "error", utc_now(), UNDISPATCHED_ERROR
    store.finish_quota_run(run)
    return UNDISPATCHED_ERROR
