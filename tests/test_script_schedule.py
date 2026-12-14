import asyncio
from datetime import datetime, timedelta, timezone
from importlib import import_module

import pytest
from apscheduler.triggers.interval import IntervalTrigger
from pydantic import BaseModel

from plombery.database import repository
from plombery.database.operations import _mark_cancelled_runs
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator import orchestrator, script_schedule
from plombery.pipeline.pipeline import Pipeline, Trigger


def test_repeated_late_fires_are_committed_once_across_batches():
    class Params(BaseModel):
        region: str = "CN"

    first = datetime(2026, 1, 1, tzinfo=timezone.utc)
    now = first + timedelta(minutes=70)
    pipe = Pipeline(id="recurring-queue", tasks=[])
    trigger = Trigger(id="minute", name="minute", params=Params(),
                      schedule=IntervalTrigger(minutes=1, start_date=first))
    script_schedule.bind_cursor(pipe, trigger, first)
    rows, following = script_schedule.record_due(pipe, trigger, now)
    assert len(rows) == 64
    assert script_schedule.bind_cursor(pipe, trigger, now) == following
    tail, following = script_schedule.record_due(pipe, trigger, now)
    assert [r.scheduled_for for r in rows + tail] == [
        first + timedelta(minutes=n) for n in range(71)
    ]
    assert all(r.status == "pending" and r.input_params == {"region": "CN"} for r in rows + tail)
    assert script_schedule.record_due(pipe, trigger, now) == ([], following)


@pytest.mark.asyncio
async def test_scheduler_rearms_until_offline_interval_is_fully_accounted_for(monkeypatch):
    now = datetime.now(timezone.utc)
    first = now - timedelta(seconds=75)
    trigger = Trigger(id="tick", name="tick", schedule=IntervalTrigger(
        seconds=1, start_date=first, end_date=first + timedelta(seconds=69),
    ))
    pipe = Pipeline(id="interval-catchup", tasks=[], triggers=[trigger])
    started = []
    all_started = asyncio.Event()

    async def launch(*, pipeline_run, **kwargs):
        started.append(pipeline_run.id)
        if len(started) == 70:
            all_started.set()

    monkeypatch.setattr(import_module("plombery.orchestrator"), "execute_pipeline", launch)
    script_schedule.bind_cursor(pipe, trigger, first)
    orchestrator.register_pipeline(pipe)
    orchestrator.start()
    try:
        await asyncio.wait_for(all_started.wait(), timeout=5)
        assert len(started) == len(set(started)) == 70
        assert orchestrator.get_job(pipe.id, trigger.id) is None
    finally:
        orchestrator.stop()
        await asyncio.sleep(0)


def test_restart_discards_legacy_queue_and_recovers_only_unstarted_occurrences():
    now = datetime.now(timezone.utc)

    def create(status):
        return repository.create_pipeline_run(PipelineRunCreate(
            pipeline_id="recovery", trigger_id="timer", start_time=now, scheduled_for=now,
            status=status, reason="scheduled",
        ))

    waiting = create("queued")
    interrupted = create("running")
    restored = create("pending")
    _mark_cancelled_runs()
    _mark_cancelled_runs()
    assert repository.get_pipeline_run(waiting.id).status == "cancelled"
    assert repository.get_pipeline_run(interrupted.id).status == "cancelled"
    assert [r.id for r in repository.list_unstarted_scripts(["recovery"])] == [restored.id]
