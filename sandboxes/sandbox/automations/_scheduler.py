"""Pure daily IST schedule calculation and durable dispatch coordination."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

# The schedule clock of Automation Tasks: daily and IST only (ADR 0147). Its Task field is a Literal that must match.
AUTOMATION_TIMEZONE = "Asia/Kolkata"
IST = ZoneInfo(AUTOMATION_TIMEZONE)

def _require_aware(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise ValueError("Scheduler time must be timezone aware")
    return now.astimezone(IST)


def _due_for_date(task, day: date) -> tuple[str, datetime, datetime]:
    hour, minute = map(int, task.schedule_time.split(":"))
    due = datetime.combine(day, time(hour, minute), IST)
    return day.isoformat(), due, due + timedelta(minutes=task.grace_minutes)


def occurrence(task, now: datetime) -> tuple[str, datetime, bool]:
    """Return local date, due instant and whether the occurrence remains within grace."""
    local = _require_aware(now)
    local_date, due, grace_end = _due_for_date(task, local.date())
    return local_date, due, due <= local <= grace_end


def next_run_at(task, *, store=None, now: datetime | None = None) -> str | None:
    """Return the next IST scheduled occurrence ISO timestamp for an enabled task."""
    if not task.enabled:
        return None
    local = _require_aware(now or datetime.now(IST))
    today_date, today_due, today_grace = _due_for_date(task, local.date())
    claimed_today = bool(store is not None and store.has_occurrence(task.id, today_date))
    if not claimed_today and local <= today_grace:
        return today_due.isoformat()
    _, tomorrow_due, _ = _due_for_date(task, local.date() + timedelta(days=1))
    return tomorrow_due.isoformat()


def dispatch_due(store, *, now: datetime) -> list:
    """Claim every due task once; out-of-grace occurrences are durably recorded as missed."""
    local = _require_aware(now)
    created = []
    for task in store.list_tasks():
        if not task.enabled: continue
        candidates = []
        y_date, y_due, y_grace = _due_for_date(task, local.date() - timedelta(days=1))
        if y_grace.date() == local.date():
            candidates.append((y_date, y_due, y_due <= local <= y_grace))
        t_date, t_due, t_grace = _due_for_date(task, local.date())
        if t_due <= local:
            candidates.append((t_date, t_due, t_due <= local <= t_grace))
        for local_date, due, in_grace in candidates:
            run = store.claim_occurrence(task, local_date, due.isoformat())
            if run and not in_grace:
                run = store.update_run(run.id, status="missed", finished_at=local.isoformat(), error="Schedule grace window expired")
            if run: created.append(run)
    return created

