import pytest

from plombery.database.operations import setup_database
from plombery.scheduling.service import validate_schedule_id, ScheduleError
from plombery.pipeline.task import Task
from plombery.pipeline.pipeline import Pipeline


@pytest.fixture(autouse=True)
def _ensure_tables():
    # TESTING=true is set by pyproject.toml, so setup_database() runs
    # Base.metadata.create_all (creating pipeline_schedules).
    setup_database()
    yield


def _pipe():
    return Pipeline(id="p1", tasks=[Task(id="a", run=lambda: None)])


def test_reserved_id_rejected():
    with pytest.raises(ScheduleError):
        validate_schedule_id(_pipe(), "_manual")


def test_invalid_chars_rejected():
    with pytest.raises(ScheduleError):
        validate_schedule_id(_pipe(), "a:b")


def test_empty_id_rejected():
    with pytest.raises(ScheduleError):
        validate_schedule_id(_pipe(), "")


def test_duplicate_schedule_rejected():
    from plombery.database.repository import create_pipeline_schedule

    create_pipeline_schedule(
        pipeline_id="p1", trigger_id="daily", trigger_type="cron", config={"hour": 9}
    )
    with pytest.raises(ScheduleError):
        validate_schedule_id(_pipe(), "daily")


def test_past_date_schedule_is_not_registered():
    """A one-time (date) schedule whose run_date already passed must NOT be
    (re)registered. APScheduler uses an in-memory jobstore, so a restart would
    otherwise rebuild this trigger from the still-present DB row and fire the
    already-run/overdue job again (reported bug). The DB row is intentionally
    retained (kept-but-not-triggered policy)."""
    from datetime import datetime, timedelta, timezone

    from plombery.database.repository import (
        create_pipeline_schedule,
        list_pipeline_schedules,
    )
    from plombery.orchestrator import orchestrator
    from plombery.pipeline._utils import get_job_id
    from plombery.scheduling.service import add_schedule_job

    past = datetime.now(timezone.utc) - timedelta(hours=1)
    create_pipeline_schedule(
        pipeline_id="p1",
        trigger_id="once",
        trigger_type="date",
        config={"run_date": past.isoformat()},
    )
    row = list_pipeline_schedules("p1")[0]

    add_schedule_job(_pipe(), row)

    # no APScheduler job for a past one-time schedule
    assert orchestrator.scheduler.get_job(get_job_id("p1", "once")) is None
    # the row is kept (not deleted)
    assert len(list_pipeline_schedules("p1")) == 1


def test_future_date_schedule_is_registered():
    """Regression guard: a one-time date schedule still in the future must be
    registered normally (the past-date guard must not over-fire)."""
    from datetime import datetime, timedelta, timezone

    from plombery.database.repository import (
        create_pipeline_schedule,
        list_pipeline_schedules,
    )
    from plombery.orchestrator import orchestrator
    from plombery.pipeline._utils import get_job_id
    from plombery.scheduling.service import add_schedule_job

    future = datetime.now(timezone.utc) + timedelta(hours=1)
    create_pipeline_schedule(
        pipeline_id="p1",
        trigger_id="once",
        trigger_type="date",
        config={"run_date": future.isoformat()},
    )
    row = list_pipeline_schedules("p1")[0]

    add_schedule_job(_pipe(), row)

    assert orchestrator.scheduler.get_job(get_job_id("p1", "once")) is not None


def test_schedule_type_can_switch_date_to_cron_and_back():
    """The run-plan panel flips the 'start' schedule's trigger_type between
    date (one-shot) and cron (daily) in place via update. Guard that a schedule
    row can switch type and that build_aps_trigger rebuilds the correct trigger
    type each time -- the frontend daily-run feature relies on this path."""
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.date import DateTrigger

    from plombery.database.repository import (
        create_pipeline_schedule,
        get_pipeline_schedule,
        update_pipeline_schedule,
    )
    from plombery.scheduling.triggers import build_aps_trigger

    # start as a one-shot date
    create_pipeline_schedule(
        pipeline_id="p1",
        trigger_id="start",
        trigger_type="date",
        config={"run_date": "2099-01-01T09:00:00+00:00"},
    )
    row = get_pipeline_schedule("p1", "start")
    assert isinstance(build_aps_trigger(row.trigger_type, row.config), DateTrigger)

    # flip to daily cron
    update_pipeline_schedule(
        "p1", "start", {"trigger_type": "cron", "config": {"hour": "9", "minute": "30"}}
    )
    row = get_pipeline_schedule("p1", "start")
    assert row.trigger_type == "cron"
    assert isinstance(build_aps_trigger(row.trigger_type, row.config), CronTrigger)

    # flip back to one-shot date
    update_pipeline_schedule(
        "p1",
        "start",
        {"trigger_type": "date", "config": {"run_date": "2099-02-01T09:00:00+00:00"}},
    )
    row = get_pipeline_schedule("p1", "start")
    assert row.trigger_type == "date"
    assert isinstance(build_aps_trigger(row.trigger_type, row.config), DateTrigger)


def test_daily_trigger_fires_each_listed_time_no_cross_product():
    """A 'daily' trigger with times ['09:00','21:30'] must fire at 09:00 and
    21:30 each day -- and NOT at the cross-product gaps (09:30, 21:00) that a
    naive single cron 'hour=9,21 minute=0,30' would produce. The construction
    is one OrTrigger of two CronTriggers, which avoids the cross-product."""
    import datetime as dt

    from apscheduler.triggers.combining import OrTrigger

    from plombery.scheduling.triggers import build_aps_trigger

    trigger = build_aps_trigger("daily", {"times": ["09:00", "21:30"]})
    assert isinstance(trigger, OrTrigger)

    # Read the member tz so the assertion is deterministic on any machine.
    tz = trigger.triggers[0].timezone
    cursor = dt.datetime(2026, 7, 3, 0, 0, tzinfo=dt.timezone.utc)
    fires = []
    for _ in range(4):
        nf = trigger.get_next_fire_time(None, cursor)
        fires.append(nf)
        cursor = nf + dt.timedelta(seconds=1)

    hhmm = [f.astimezone(tz).strftime("%H:%M") for f in fires]
    assert hhmm == ["09:00", "21:30", "09:00", "21:30"]
    # the 3rd fire is the next day's 09:00
    assert (fires[2].date() - fires[0].date()).days == 1


def test_daily_config_canonicalizes_and_rejects_bad_input():
    """DailyConfig must reject empty/malformed/out-of-range times and store a
    canonical zero-padded, deduped, sorted list. build_aps_trigger surfaces bad
    input as ScheduleConfigError (-> HTTP 422)."""
    from pydantic import ValidationError

    from plombery.scheduling.triggers import (
        DailyConfig,
        ScheduleConfigError,
        build_aps_trigger,
    )

    # canonicalization: dedupe + sort + zero-pad (input is out of order, dup, short)
    cfg = DailyConfig(times=["21:30", "9:5", "09:00", "21:30"])
    assert cfg.times == ["09:00", "09:05", "21:30"]

    # empty list rejected at the model layer
    with pytest.raises(ValidationError):
        DailyConfig(times=[])

    # build_aps_trigger surfaces invalid input as ScheduleConfigError
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("daily", {"times": []})
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("daily", {"times": ["09:00", "25:99"]})
    with pytest.raises(ScheduleConfigError):
        build_aps_trigger("daily", {"times": ["not-a-time"]})


def test_daily_schedule_round_trips_and_switches_in_place():
    """A 'daily' schedule row round-trips through the repository and
    build_aps_trigger rebuilds an OrTrigger. The run-plan panel can flip a
    one-shot 'date' start schedule to 'daily' in place via update (the path the
    frontend takes when the user toggles 每天运行 on and saves)."""
    from apscheduler.triggers.combining import OrTrigger
    from apscheduler.triggers.date import DateTrigger

    from plombery.database.repository import (
        create_pipeline_schedule,
        get_pipeline_schedule,
        update_pipeline_schedule,
    )
    from plombery.scheduling.triggers import build_aps_trigger

    # start as a one-shot date
    create_pipeline_schedule(
        pipeline_id="p1",
        trigger_id="start",
        trigger_type="date",
        config={"run_date": "2099-01-01T09:00:00+00:00"},
    )
    row = get_pipeline_schedule("p1", "start")
    assert isinstance(build_aps_trigger(row.trigger_type, row.config), DateTrigger)

    # flip to daily in place
    update_pipeline_schedule(
        "p1",
        "start",
        {"trigger_type": "daily", "config": {"times": ["09:00", "21:30"]}},
    )
    row = get_pipeline_schedule("p1", "start")
    assert row.trigger_type == "daily"
    assert row.config["times"] == ["09:00", "21:30"]
    assert isinstance(build_aps_trigger(row.trigger_type, row.config), OrTrigger)


def test_daily_schedule_registers_exactly_one_job():
    """A 'daily' schedule must register a SINGLE APScheduler job (the OrTrigger
    holds the multiple fire points), not one job per listed time."""
    from plombery.database.repository import (
        create_pipeline_schedule,
        list_pipeline_schedules,
    )
    from plombery.orchestrator import orchestrator
    from plombery.pipeline._utils import get_job_id
    from plombery.scheduling.service import add_schedule_job

    create_pipeline_schedule(
        pipeline_id="p1",
        trigger_id="daily1",
        trigger_type="daily",
        config={"times": ["09:00", "13:30", "21:30"]},
    )
    row = list_pipeline_schedules("p1")[0]

    add_schedule_job(_pipe(), row)

    assert orchestrator.scheduler.get_job(get_job_id("p1", "daily1")) is not None
    assert len(orchestrator.scheduler.get_jobs()) == 1
