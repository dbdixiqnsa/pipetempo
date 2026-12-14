"""Build APScheduler triggers from validated UI config, and config schemas."""

import re
from datetime import datetime
from typing import Optional

from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from pydantic import BaseModel, ValidationError, field_validator, model_validator


class ScheduleConfigError(ValueError):
    """Raised when a schedule's trigger_type/config is invalid (maps to HTTP 422)."""


_FORBIDDEN_KEYS = {"timezone"}


class DateConfig(BaseModel):
    run_date: datetime  # Pydantic v2 parses ISO; tz-aware enforced below

    @model_validator(mode="after")
    def _check_tz(self):
        if self.run_date.tzinfo is None:
            raise ValueError(
                "run_date must be timezone-aware (include an offset, e.g. +08:00)"
            )
        return self


class IntervalConfig(BaseModel):
    seconds: Optional[float] = None
    minutes: Optional[float] = None
    hours: Optional[float] = None
    days: Optional[float] = None
    start_date: Optional[datetime] = None

    @model_validator(mode="after")
    def _at_least_one_positive(self):
        fields = (self.seconds, self.minutes, self.hours, self.days)
        if not any(isinstance(f, (int, float)) and f > 0 for f in fields):
            raise ValueError(
                "interval requires at least one positive seconds/minutes/hours/days"
            )
        if any(isinstance(f, (int, float)) and f < 0 for f in fields):
            raise ValueError("interval values must be non-negative")
        return self


class CronConfig(BaseModel):
    year: Optional[str] = "*"
    month: Optional[str] = "*"
    day: Optional[str] = "*"
    week: Optional[str] = "*"
    day_of_week: Optional[str] = "*"
    hour: Optional[str] = "*"
    minute: Optional[str] = "*"
    second: Optional[str] = "0"


_TIME_RE = re.compile(r"^(\d{1,2}):(\d{1,2})$")


class DailyConfig(BaseModel):
    """Daily-at-fixed-times schedule. ``times`` is a list of "HH:MM" strings.
    The validator rejects empty/malformed/out-of-range input and stores a
    canonical zero-padded, deduped, chronologically-sorted list. Built into an
    OrTrigger of per-time CronTriggers (one APScheduler job, multiple fire
    points) -- see build_aps_trigger's 'daily' branch. Times fire in the
    scheduler's local timezone (the 'timezone' key is forbidden in config)."""

    times: list[str]

    @field_validator("times")
    @classmethod
    def _normalize(cls, value):
        if not isinstance(value, list) or len(value) == 0:
            raise ValueError("times must be a non-empty list of HH:MM strings")
        normalized: list[str] = []
        for t in value:
            if not isinstance(t, str):
                raise ValueError(f"invalid time {t!r}: expected an HH:MM string")
            m = _TIME_RE.match(t.strip())
            if not m:
                raise ValueError(f"invalid time {t!r}: expected HH:MM")
            hour, minute = int(m.group(1)), int(m.group(2))
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError(f"time {t!r} out of range (hour 0-23, minute 0-59)")
            normalized.append(f"{hour:02d}:{minute:02d}")
        # dedupe + chronological sort (zero-padded HH:MM sorts lexicographically)
        return sorted(set(normalized))


_CONFIG_MODELS = {
    "date": (DateConfig, DateTrigger),
    "interval": (IntervalConfig, IntervalTrigger),
    "cron": (CronConfig, CronTrigger),
    # 'daily' is built via a dedicated branch in build_aps_trigger (OrTrigger of
    # CronTriggers), so no trigger class is paired here.
    "daily": (DailyConfig, None),
}


def build_aps_trigger(trigger_type: str, config: dict):
    """Validate config and construct an APScheduler BaseTrigger.

    Raises ScheduleConfigError on any invalid input.
    """
    if not isinstance(config, dict) or (_FORBIDDEN_KEYS & set(config.keys())):
        raise ScheduleConfigError(
            "invalid or forbidden keys in config (timezone is not allowed)"
        )

    if trigger_type not in _CONFIG_MODELS:
        raise ScheduleConfigError(f"unknown trigger_type {trigger_type!r}")

    model_cls, trigger_cls = _CONFIG_MODELS[trigger_type]
    try:
        validated = model_cls.model_validate(config)
    except ValidationError as exc:
        raise ScheduleConfigError(str(exc)) from exc

    # 'daily' composes one OrTrigger of per-time CronTriggers; it cannot use the
    # generic trigger_cls(**fields) path because OrTrigger takes a trigger list.
    if trigger_type == "daily":
        members = []
        for t in validated.times:
            hour, minute = t.split(":")
            members.append(CronTrigger(hour=int(hour), minute=int(minute)))
        return OrTrigger(members)

    try:
        return trigger_cls(**validated.model_dump(exclude_none=True))
    except (TypeError, ValueError, KeyError) as exc:
        raise ScheduleConfigError(f"invalid trigger parameters: {exc}") from exc
