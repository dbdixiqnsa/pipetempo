from datetime import datetime, timezone, timedelta
import pytest
from plombery.scheduling.timing import validate_task_timing, TaskTimingError
from plombery.pipeline.task import Task
from plombery.pipeline.pipeline import Pipeline


@pytest.fixture(autouse=True)
def _ensure_tables():
    # TESTING=true is set by pyproject.toml, so setup_database() runs
    # Base.metadata.create_all (creating task_timing, needed by load_task_timings).
    from plombery.database.operations import setup_database
    setup_database()
    yield


def _pipe(tasks):
    return Pipeline(id="p", tasks=[Task(id=t, run=lambda: None) for t in tasks])


def test_unknown_task_rejected():
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a"]), [{"task_id": "zzz"}])


def test_negative_delay_rejected():
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a"]), [{"task_id": "a", "delay_seconds": -1}])


def test_delay_bound_enforced():
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a"]), [{"task_id": "a", "delay_seconds": 10**6}])


def test_start_at_naive_rejected():
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a"]), [{"task_id": "a", "start_at": "2026-06-25T09:00:00"}])


def _iso(dt):
    return dt.isoformat()


def test_start_at_must_be_non_decreasing_along_order():
    # A.start_at=10:00 then C.start_at=09:00 -> later task earlier than an
    # earlier task's start_at -> reject.
    base = datetime(2026, 6, 25, 9, 0, tzinfo=timezone.utc)
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a", "b", "c"]), [
            {"task_id": "a", "start_at": _iso(base + timedelta(hours=1))},
            {"task_id": "c", "start_at": _iso(base)},
        ])


def test_delay_does_not_push_start_at_ordering():
    # start_at is exclusive over delay, so a delay on an earlier task must NOT
    # push the cursor past a later task's start_at. A 09:00, B delay 2h,
    # C start_at 09:30 -> start_at values 09:00 then 09:30 are non-decreasing
    # -> accepted (under the old delay-cursor rule this would have been rejected).
    base = datetime(2026, 6, 25, 9, 0, tzinfo=timezone.utc)
    validate_task_timing(_pipe(["a", "b", "c"]), [
        {"task_id": "a", "start_at": _iso(base)},
        {"task_id": "b", "delay_seconds": 7200},
        {"task_id": "c", "start_at": _iso(base + timedelta(minutes=30))},
    ])


def test_cursor_allows_later_start_at():
    base = datetime(2026, 6, 25, 9, 0, tzinfo=timezone.utc)
    # A 09:00, B delay 10min, C start_at 10:30 -> non-decreasing -> OK
    validate_task_timing(_pipe(["a", "b", "c"]), [
        {"task_id": "a", "start_at": _iso(base)},
        {"task_id": "b", "delay_seconds": 600},
        {"task_id": "c", "start_at": _iso(base + timedelta(hours=1, minutes=30))},
    ])


def test_total_delay_bound_allows_under_7_days():
    validate_task_timing(_pipe(["a", "b"]), [
        {"task_id": "a", "delay_seconds": 86400},
        {"task_id": "b", "delay_seconds": 86400},
    ])  # 2 days total <= 7-day cap -> OK


def test_total_delay_bound_rejects_over_7_days():
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a", "b"]), [
            {"task_id": "a", "delay_seconds": 7 * 86400},
            {"task_id": "b", "delay_seconds": 86400},
        ])  # 8 days > 7-day cap -> reject


def test_load_task_timings_filters_orphans_and_disabled():
    from plombery.database.repository import set_task_timing
    from plombery.scheduling.timing import load_task_timings
    pipe = _pipe(["a", "b"])
    # gate for a (enabled), gate for ghost task zzz (orphan), and a disabled gate for b
    set_task_timing("p", [
        {"task_id": "a", "delay_seconds": 5},
        {"task_id": "zzz", "delay_seconds": 9},       # orphan (not in pipe)
        {"task_id": "b", "delay_seconds": 1, "enabled": False},  # disabled
    ])
    result = load_task_timings(pipe)
    assert set(result) == {"a"}            # orphan zzz dropped, disabled b dropped
    assert result["a"].delay_seconds == 5


def test_malformed_start_at_raises_task_timing_error():
    with pytest.raises(TaskTimingError):
        validate_task_timing(_pipe(["a"]), [{"task_id": "a", "start_at": "not-a-date"}])


def test_start_at_masks_delay_from_caps():
    # A delay that start_at will mask (never run) must NOT count toward the
    # per-task cap or the 7-day total. 10 days > 24h cap, but start_at wins.
    base = datetime(2026, 6, 25, 9, 0, tzinfo=timezone.utc)
    validate_task_timing(_pipe(["a"]), [
        {"task_id": "a", "start_at": _iso(base), "delay_seconds": 10 * 86400},
    ])


def test_disabled_gate_skipped_in_validation():
    # A disabled gate with an out-of-order start_at must NOT be rejected: the
    # executor never consults a disabled gate's start_at.
    base = datetime(2026, 6, 25, 9, 0, tzinfo=timezone.utc)
    validate_task_timing(_pipe(["a", "b"]), [
        {"task_id": "a", "start_at": _iso(base + timedelta(hours=1))},
        {"task_id": "b", "start_at": _iso(base), "enabled": False},
    ])


def test_disabled_large_delay_skipped_from_total():
    # a's 1-day delay is at the per-task cap (allowed); b's disabled 7-day delay
    # must NOT count toward the 7-day total cap (or total would be 8 days). Since
    # b is disabled, only a's 1 day counts -> accepted.
    validate_task_timing(_pipe(["a", "b"]), [
        {"task_id": "a", "delay_seconds": 86400},
        {"task_id": "b", "delay_seconds": 7 * 86400, "enabled": False},
    ])
