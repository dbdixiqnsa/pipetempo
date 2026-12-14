from datetime import datetime, timezone
import pytest
from plombery.scheduling.triggers import build_aps_trigger, ScheduleConfigError


def test_build_cron_trigger():
    trig = build_aps_trigger("cron", {"minute": "0", "hour": "9"})
    assert trig.__class__.__name__ == "CronTrigger"


def test_build_interval_trigger():
    trig = build_aps_trigger("interval", {"minutes": 5})
    assert trig.__class__.__name__ == "IntervalTrigger"


def test_build_date_trigger_tz_aware():
    trig = build_aps_trigger("date", {"run_date": "2026-06-25T09:00:00+00:00"})
    assert trig.__class__.__name__ == "DateTrigger"


def test_date_naive_rejected():
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("date", {"run_date": "2026-06-25T09:00:00"})


def test_invalid_cron_rejected():
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("cron", {"minute": "not-a-cron"})


def test_interval_negative_rejected():
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("interval", {"minutes": -5})


def test_unknown_type_rejected():
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("weekly", {})


def test_timezone_in_config_rejected():
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("cron", {"minute": "0", "timezone": "UTC"})
