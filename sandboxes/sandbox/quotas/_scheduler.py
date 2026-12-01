"""In-process timer that wakes the Quota Refresher every five minutes at wall-clock multiples of five.

The timer only wakes; the durable claim decides whether a Scheduled Refresher Run is due, so a tick that is
early for the Ping Interval claims nothing and creates no run. A tick has the same effect as
`POST /api/quotas/refresh` with `{"source":"cron"}`.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from ._dispatch import abandon_undispatched_run
from ._models import QuotaNotDue, Run

logger = logging.getLogger(__name__)

TICK_SECONDS = 300  # Ping Intervals are multiples of five minutes, so this is the finest useful wake-up.


def seconds_until_next_tick(now: float) -> float:
    return max(1.0, TICK_SECONDS - now % TICK_SECONDS)


def run_scheduled_tick(store, dispatch: Callable[[Run], object]) -> Run | None:
    """Claim and dispatch one Scheduled Refresher Run if one is due; return it, or None when nothing started."""
    try:
        run = store.claim_quota_run("cron", only_if_due=True)
    except QuotaNotDue:
        return None
    if run is None:  # Another run already holds the claim.
        return None
    try:
        dispatch(run)
    except Exception:
        abandon_undispatched_run(store, run)
        raise
    return run


def start_quota_scheduler(store, dispatch: Callable[[Run], object], *, clock=time.time) -> Callable[[], None]:
    """Start the daemon timer thread and return its stop function, which joins the thread."""
    halted = threading.Event()

    def run() -> None:
        while not halted.wait(seconds_until_next_tick(clock())):
            try:
                run_scheduled_tick(store, dispatch)
            except Exception as exc:
                # Log the type only, never the message: it may carry provider or storage detail. The next tick retries.
                logger.warning("Scheduled Quota Refresher tick failed (%s).", type(exc).__name__)

    thread = threading.Thread(target=run, name="quota-refresher-timer", daemon=True)
    thread.start()

    def stop() -> None:
        halted.set()
        thread.join()

    return stop
