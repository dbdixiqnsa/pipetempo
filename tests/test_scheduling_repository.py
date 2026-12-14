import pytest

from plombery.database.operations import setup_database
from plombery.database.repository import (
    create_pipeline_schedule,
    list_pipeline_schedules,
    get_pipeline_schedule,
    update_pipeline_schedule,
    delete_pipeline_schedule,
    delete_pipeline_schedules,
    set_task_timing,
    list_task_timing,
    delete_task_timing,
)


@pytest.fixture(autouse=True)
def _ensure_tables():
    # TESTING=true is set by pyproject.toml, so setup_database() runs
    # Base.metadata.create_all (creating pipeline_schedules / task_timing).
    setup_database()
    yield


def test_schedule_crud():
    s = create_pipeline_schedule(
        pipeline_id="p1", trigger_id="daily", trigger_type="cron", config={"hour": 9}
    )
    assert s.id and s.trigger_id == "daily"
    assert get_pipeline_schedule("p1", "daily").id == s.id
    assert len(list_pipeline_schedules("p1")) == 1

    update_pipeline_schedule("p1", "daily", {"paused": True})
    assert get_pipeline_schedule("p1", "daily").paused is True

    delete_pipeline_schedule("p1", "daily")
    assert get_pipeline_schedule("p1", "daily") is None
    # re-create + bulk delete
    create_pipeline_schedule(
        pipeline_id="p1", trigger_id="daily", trigger_type="cron", config={"hour": 9}
    )
    delete_pipeline_schedules("p1")
    assert list_pipeline_schedules("p1") == []


def test_task_timing_replace_semantics():
    set_task_timing("p1", [{"task_id": "a", "delay_seconds": 5}, {"task_id": "b"}])
    assert {t.task_id for t in list_task_timing("p1")} == {"a", "b"}

    # replace: b dropped, c added; a kept (with updated delay)
    set_task_timing("p1", [{"task_id": "a", "delay_seconds": 9}, {"task_id": "c"}])
    items = {t.task_id: t for t in list_task_timing("p1")}
    assert set(items) == {"a", "c"}
    assert items["a"].delay_seconds == 9

    delete_task_timing("p1")
    assert list_task_timing("p1") == []


def test_task_timing_start_at_converted_to_utc():
    # +08:00 input must be stored as the equivalent UTC instant (01:00),
    # not kept as 09:00 (which SQLite would strip + AwareDateTime mislabel as UTC).
    from plombery.database.repository import set_task_timing, list_task_timing
    set_task_timing("p_tz", [{"task_id": "a", "start_at": "2026-06-25T09:00:00+08:00"}])
    rows = list_task_timing("p_tz")
    assert len(rows) == 1
    stored = rows[0].start_at
    # stored must be tz-aware UTC == 01:00 (not 09:00)
    assert stored.tzinfo is not None
    assert stored.hour == 1, f"expected 01:00 UTC after +08:00 conversion, got {stored}"
    set_task_timing("p_tz", [])  # cleanup
