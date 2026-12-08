"""Characterization of the default timezone and the automation schedule clock (ADR 0148 decision 2, ADR 0147).

The factory default (settings, sandbox launch) and the automation schedule (IST only, daily) were written as the same
literal in several modules. These tests pin today's values and behavior so naming the constants cannot change them.
"""

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import get_args
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from sandbox import config
from sandbox.automations import _scheduler, next_run_at, occurrence
from sandbox.automations._models import Task
from sandbox.automations._scheduler import AUTOMATION_TIMEZONE
from sandbox.config import resolve_timezone
from sandbox.quotas._policy import NoPingPeriod
from shared.image import LOCAL_STARTUP_SCRIPT

BASH = shutil.which("bash")
TIMEZONES_JSON = Path(__file__).resolve().parents[2] / "dashboard/packages/types/src/timezones.json"

IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc
# The fallback is read at import time, so an inherited TZ or DEFAULT_TIMEZONE makes the unpatched default something else.
_PROCESS_SETS_A_ZONE = bool(os.environ.get("TZ") or os.environ.get("DEFAULT_TIMEZONE"))


def _task(schedule_time="09:00", grace_minutes=30, enabled=True, task_id="task-1"):
    return SimpleNamespace(id=task_id, schedule_time=schedule_time, grace_minutes=grace_minutes, enabled=enabled)


class _Store:
    def __init__(self, claimed=()):
        self.claimed = set(claimed)

    def has_occurrence(self, task_id, local_date):
        return (task_id, local_date) in self.claimed


# --- Default timezone (sandbox/config.py) ---------------------------------------------------------------------------


@pytest.mark.skipif(_PROCESS_SETS_A_ZONE, reason="this process sets TZ or DEFAULT_TIMEZONE, so the fallback is not the default")
def test_with_nothing_set_the_factory_default_timezone_is_asia_kolkata():
    assert resolve_timezone(env={}) == "Asia/Kolkata"


@patch.dict(os.environ, {"TZ": "", "DEFAULT_TIMEZONE": ""})
def test_the_fallback_is_the_module_default_when_the_environment_names_no_zone():
    assert resolve_timezone(env={}) == config.DEFAULT_TIMEZONE


def test_default_timezone_wins_over_tz_and_the_fallback_applies_last():
    assert resolve_timezone(env={"DEFAULT_TIMEZONE": "America/New_York"}) == "America/New_York"
    assert resolve_timezone(env={"TZ": "Europe/London"}) == "Europe/London"
    assert resolve_timezone(env={"DEFAULT_TIMEZONE": "Asia/Tokyo", "TZ": "UTC"}) == "Asia/Tokyo"


def test_the_quota_no_ping_period_defaults_to_asia_kolkata():
    assert NoPingPeriod().timezone == "Asia/Kolkata"
    assert NoPingPeriod().model_dump()["timezone"] == "Asia/Kolkata"


# --- Automation schedule clock (automations/_scheduler.py) ---------------------------------------------------------


def test_automation_task_timezone_is_pinned_to_asia_kolkata():
    assert Task.model_fields["timezone"].default == "Asia/Kolkata"


def test_occurrence_is_the_local_ist_date_due_instant_and_grace_membership():
    task = _task()
    just_inside = datetime(2026, 12, 3, 9, 10, tzinfo=IST)
    local_date, due, in_grace = occurrence(task, just_inside)
    assert local_date == "2026-12-03"
    assert due == datetime(2026, 12, 3, 9, 0, tzinfo=IST)
    assert due.utcoffset() == timedelta(hours=5, minutes=30)
    assert in_grace is True


def test_occurrence_reads_an_aware_instant_in_ist_regardless_of_its_offset():
    # 03:40 UTC is 09:10 IST on the same date.
    assert occurrence(_task(), datetime(2026, 12, 3, 3, 40, tzinfo=UTC)) == ("2026-12-03", datetime(2026, 12, 3, 9, 0, tzinfo=IST), True)


def test_occurrence_after_the_grace_window_is_not_in_grace():
    assert occurrence(_task(), datetime(2026, 12, 3, 9, 31, tzinfo=IST))[2] is False


def test_occurrence_before_the_due_time_is_not_in_grace():
    assert occurrence(_task(), datetime(2026, 12, 3, 8, 59, tzinfo=IST))[2] is False


def test_occurrence_refuses_a_naive_time():
    with pytest.raises(ValueError, match="timezone aware"):
        occurrence(_task(), datetime(2026, 12, 3, 9, 10))


def test_next_run_is_today_before_the_due_time_and_tomorrow_after_the_grace_window():
    task = _task()
    assert next_run_at(task, now=datetime(2026, 12, 3, 8, 0, tzinfo=IST)) == "2026-12-03T09:00:00+05:30"
    assert next_run_at(task, now=datetime(2026, 12, 3, 9, 45, tzinfo=IST)) == "2026-12-04T09:00:00+05:30"


def test_next_run_is_tomorrow_once_today_is_already_claimed_inside_its_grace_window():
    task = _task()
    store = _Store(claimed={("task-1", "2026-12-03")})
    assert next_run_at(task, store=store, now=datetime(2026, 12, 3, 9, 10, tzinfo=IST)) == "2026-12-04T09:00:00+05:30"


def test_next_run_is_none_for_a_disabled_task():
    assert next_run_at(_task(enabled=False), now=datetime(2026, 12, 3, 8, 0, tzinfo=IST)) is None


def test_next_run_reads_the_clock_in_ist_when_given_a_utc_instant():
    # 02:30 UTC is 08:00 IST: still before today's 09:00 occurrence.
    assert next_run_at(_task(), now=datetime(2026, 12, 3, 2, 30, tzinfo=UTC)) == "2026-12-03T09:00:00+05:30"


# --- Named constants agree with the values they replace (ADR 0148, decision 2) --------------------------------------


def test_the_factory_default_timezone_is_named_once_and_the_quota_default_follows_it():
    assert config.FACTORY_DEFAULT_TIMEZONE == "Asia/Kolkata"
    assert NoPingPeriod.model_fields["timezone"].default == config.FACTORY_DEFAULT_TIMEZONE
    with pytest.raises(ValidationError, match=f"for example {re.escape(config.FACTORY_DEFAULT_TIMEZONE)} or UTC"):
        NoPingPeriod(timezone="Mars/Olympus")


def test_the_automation_clock_is_named_and_its_task_literal_is_pinned_to_it():
    # The Literal stays as written (a Literal cannot take a constant); this test is the agreement between the two.
    field = Task.model_fields["timezone"]
    assert get_args(field.annotation) == (AUTOMATION_TIMEZONE,)
    assert field.default == AUTOMATION_TIMEZONE
    assert AUTOMATION_TIMEZONE == "Asia/Kolkata"
    assert _scheduler.IST.key == AUTOMATION_TIMEZONE


def _startup_target_tz_expression() -> tuple[str, str]:
    assignments = [
        line.strip()
        for line in LOCAL_STARTUP_SCRIPT.read_text(encoding="utf-8").splitlines()
        if line.lstrip().startswith("TARGET_TZ=")
    ]
    assert len(assignments) == 1, f"expected a single TARGET_TZ assignment in startup.sh, got {assignments!r}"
    expression = assignments[0]
    match = re.fullmatch(r'TARGET_TZ="\$\{TZ:-\$\{DEFAULT_TIMEZONE:-([^}]+)\}\}"', expression)
    assert match, f"unexpected TARGET_TZ expression in startup.sh: {expression!r}"
    return expression, match.group(1)


def test_startup_script_timezone_fallback_agrees_with_factory_default():
    _, fallback = _startup_target_tz_expression()
    assert fallback == config.FACTORY_DEFAULT_TIMEZONE


@pytest.mark.skipif(BASH is None, reason="bash is not installed, so startup.sh timezone expansion cannot be run")
@pytest.mark.parametrize(
    ("env_overrides", "expected"),
    [
        ({}, config.FACTORY_DEFAULT_TIMEZONE),
        ({"TZ": "", "DEFAULT_TIMEZONE": ""}, config.FACTORY_DEFAULT_TIMEZONE),
        ({"DEFAULT_TIMEZONE": "America/New_York"}, "America/New_York"),
        ({"DEFAULT_TIMEZONE": "America/New_York", "TZ": "Europe/London"}, "Europe/London"),
    ],
)
def test_startup_script_timezone_expression_resolves_tz_then_default_timezone_then_fallback(env_overrides, expected):
    expression, _ = _startup_target_tz_expression()
    result = subprocess.run(
        [BASH, "-c", f'set -euo pipefail\n{expression}\nprintf "%s" "$TARGET_TZ"'],
        env={"PATH": str(Path(BASH).parent), **env_overrides},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == expected


def test_dashboard_timezones_json_agrees_with_backend_constants():
    expected = {
        "factory_default_timezone": config.FACTORY_DEFAULT_TIMEZONE,
        "automation_timezone": AUTOMATION_TIMEZONE,
    }
    raw = TIMEZONES_JSON.read_text(encoding="utf-8")
    assert json.loads(raw) == expected
    assert raw == json.dumps(expected, indent=2) + "\n"
