"""Quota Refresher settings: per-provider ping toggles, scheduling cadence, and the no-ping period."""

from datetime import datetime, timedelta
import re
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from sandbox.config import FACTORY_DEFAULT_TIMEZONE
from sandbox.providers import titles

# Dashboard order; also the order in which a settings change is summarised. Declared in the Provider Registry.
PROVIDER_TITLES = titles()
# A tick that arrives this much before the interval has elapsed still counts as due, so
# scheduler jitter never stretches a 30 minute cadence into 35.
DUE_TOLERANCE = timedelta(seconds=90)
_CLOCK = re.compile(r"[01][0-9]:[0-5][0-9]|2[0-3]:[0-5][0-9]")


def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


class PingSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    antigravity: StrictBool = True
    codex: StrictBool = True
    claude: StrictBool = True
    opencode: StrictBool = True


class NoPingPeriod(BaseModel):
    """Daily window, in `timezone` wall-clock time, during which scheduled runs observe but never ping."""

    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool = True
    start: str = "00:00"
    end: str = "06:00"
    timezone: str = FACTORY_DEFAULT_TIMEZONE

    @field_validator("start", "end")
    @classmethod
    def clock_time(cls, value: str) -> str:
        if not _CLOCK.fullmatch(value):
            raise ValueError("must be a 24-hour time written HH:MM between 00:00 and 23:59")
        return value

    @field_validator("timezone")
    @classmethod
    def iana_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (KeyError, ValueError, OSError):
            raise ValueError(f"{value!r} is not a known IANA time zone, for example {FACTORY_DEFAULT_TIMEZONE} or UTC") from None
        return value

    @model_validator(mode="after")
    def distinct_bounds(self):
        if self.enabled and self.start == self.end:
            raise ValueError("start and end must differ while the no-ping period is enabled")
        return self

    def contains(self, moment: datetime) -> bool:
        """Compare the local time of day, so DST shifts move the period with the wall clock."""
        if not self.enabled:
            return False
        local = moment.astimezone(ZoneInfo(self.timezone))
        now, start, end = local.hour * 60 + local.minute, _minutes(self.start), _minutes(self.end)
        return start <= now < end if start < end else now >= start or now < end


class QuotaPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ping: PingSettings = Field(default_factory=PingSettings)
    interval_minutes: Annotated[int, Field(strict=True)] = 30
    no_ping: NoPingPeriod = Field(default_factory=NoPingPeriod)

    @field_validator("interval_minutes")
    @classmethod
    def interval_steps(cls, value: int) -> int:
        # The refresher timer ticks every 5 minutes, so any other interval would silently behave as the next step up.
        if value < 5 or value > 360 or value % 5:
            raise ValueError("Must be a multiple of 5 between 5 and 360")
        return value

    def ping_allowed(self, provider: str) -> bool:
        return getattr(self.ping, provider, False) is True

    def next_scheduled_at(self, last_scheduled_at: datetime | None) -> datetime | None:
        if last_scheduled_at is None:
            return None
        return last_scheduled_at + timedelta(minutes=self.interval_minutes)

    def scheduled_run_due(self, last_scheduled_at: datetime | None, now: datetime) -> bool:
        if last_scheduled_at is None or last_scheduled_at > now:  # Never run, or the clock moved backwards.
            return True
        return now - last_scheduled_at >= timedelta(minutes=self.interval_minutes) - DUE_TOLERANCE


def describe_policy_change(old: QuotaPolicy, new: QuotaPolicy) -> str:
    """Audit text such as "Codex pings off; interval 60 min"; empty when nothing changed."""
    parts = [f"{title} pings {'on' if getattr(new.ping, name) else 'off'}"
             for name, title in PROVIDER_TITLES.items() if getattr(new.ping, name) != getattr(old.ping, name)]
    if new.interval_minutes != old.interval_minutes:
        parts.append(f"interval {new.interval_minutes} min")
    before, after = old.no_ping, new.no_ping
    window = f"{after.start}-{after.end} {after.timezone}"
    if after.enabled != before.enabled:
        parts.append(f"No-ping period on ({window})" if after.enabled else "No-ping period off")
    elif after != before:
        parts.append(f"No-ping period {window}" + ("" if after.enabled else " (off)"))
    return "; ".join(parts)
