import subprocess
import sys
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from apscheduler.triggers.date import DateTrigger

from plombery.database.repository import (
    clear_finished_runs,
    count_active_runs,
    create_pipeline_run,
    list_pipeline_runs,
)
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator import executor
from plombery.orchestrator.executor import execute_pipeline
from plombery.pipeline.pipeline import Pipeline, Trigger
from plombery.pipeline.task import Task
from plombery.schemas import PipelineRunStatus


def _utcnow():
    return datetime.now(timezone.utc)


def test_clear_finished_runs_deletes_skipped():
    skipped = create_pipeline_run(
        PipelineRunCreate(
            start_time=_utcnow(),
            pipeline_id="skip-clear-1",
            trigger_id="t",
            status=PipelineRunStatus.SKIPPED,
        )
    )
    deleted = clear_finished_runs()
    assert skipped.id in deleted


def test_count_active_runs_ignores_skipped():
    # A SKIPPED run is terminal, not active — it must not block future fires.
    create_pipeline_run(
        PipelineRunCreate(
            start_time=_utcnow(),
            pipeline_id="skip-clear-2",
            trigger_id="t",
            status=PipelineRunStatus.SKIPPED,
        )
    )
    assert count_active_runs("skip-clear-2") == 0


async def _task_ok(prev=None, params=None):
    return {"ok": True}


def _noop_spawn(pipeline, pipeline_run, params, apply_task_timing):
    """A worker that reports completion and exits."""
    return subprocess.Popen(
        [sys.executable, "-c", """print('{"type":"status","status":"completed"}')"""],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )


@pytest.mark.asyncio
async def test_scheduled_run_starts_when_pipeline_busy(reset_orchestrator, clean_db_tables):
    from plombery.orchestrator import orchestrator

    pipe = Pipeline(id="skip1", tasks=[Task(id="a", run=_task_ok)])
    orchestrator.register_pipeline(pipe)
    trigger = Trigger(id="t1", name="T1", schedule=DateTrigger())

    # Pre-create an in-flight RUNNING run for this pipeline (pipeline is busy).
    create_pipeline_run(
        PipelineRunCreate(
            start_time=_utcnow(),
            pipeline_id="skip1",
            trigger_id="t1",
            status=PipelineRunStatus.RUNNING,
        )
    )

    with patch.object(executor, "_spawn_worker", side_effect=_noop_spawn) as spawn_mock, patch(
        "plombery.orchestrator.executor._send_pipeline_event"
    ):
        # Scheduled fire: no pipeline_run supplied.
        await execute_pipeline(pipe, trigger=trigger, apply_task_timing=False)

    spawn_mock.assert_called_once()
    new_run, busy_run = list_pipeline_runs(pipeline_id="skip1")
    assert new_run.scheduled_for is not None
    assert new_run.status == "completed"
    assert busy_run.status == "running"


@pytest.mark.asyncio
async def test_service_remains_controllable_beyond_recent_run_history():
    from plombery.api.routers.pipelines import get_pipeline
    from plombery.orchestrator import orchestrator

    pipe = Pipeline(id="old-service", tasks=[Task(id="a", run=_task_ok)], pipeline_type="service")
    orchestrator.register_pipeline(pipe)
    row = PipelineRunCreate(
        start_time=_utcnow(), pipeline_id=pipe.id, trigger_id="timer",
        status=PipelineRunStatus.RUNNING,
    )
    active = create_pipeline_run(row)
    for _ in range(30):
        create_pipeline_run(row.model_copy(update={"status": PipelineRunStatus.SKIPPED}))

    assert all(run.id != active.id for run in list_pipeline_runs(pipe.id))
    assert get_pipeline(pipe.id)["active_run"]["id"] == active.id
    latest = list_pipeline_runs(pipe.id)[0].id
    await execute_pipeline(pipe)  # a scheduled fire while the service is active
    assert list_pipeline_runs(pipe.id)[0].id == latest


@pytest.mark.asyncio
async def test_scheduled_run_proceeds_when_idle(reset_orchestrator, clean_db_tables):
    from plombery.orchestrator import orchestrator

    pipe = Pipeline(id="skip2", tasks=[Task(id="a", run=_task_ok)])
    orchestrator.register_pipeline(pipe)
    trigger = Trigger(id="t1", name="T1", schedule=DateTrigger())

    with patch.object(executor, "_spawn_worker", side_effect=_noop_spawn) as spawn_mock, patch(
        "plombery.orchestrator.executor._send_pipeline_event"
    ):
        # Scheduled fire, no pre-existing active run → guard passes.
        await execute_pipeline(pipe, trigger=trigger, apply_task_timing=False)

    spawn_mock.assert_called_once()  # proceeded to spawn a worker


@pytest.mark.asyncio
async def test_manual_run_bypasses_guard_when_busy(reset_orchestrator, clean_db_tables):
    from plombery.orchestrator import orchestrator

    pipe = Pipeline(id="skip3", tasks=[Task(id="a", run=_task_ok)])
    orchestrator.register_pipeline(pipe)
    trigger = Trigger(id="t1", name="T1", schedule=DateTrigger())

    # Pipeline is busy (in-flight scheduled run).
    create_pipeline_run(
        PipelineRunCreate(
            start_time=_utcnow(),
            pipeline_id="skip3",
            trigger_id="t1",
            status=PipelineRunStatus.RUNNING,
        )
    )
    # Manual run: a PENDING row supplied by the caller (mirrors run_pipeline_now).
    manual_run = create_pipeline_run(
        PipelineRunCreate(
            start_time=_utcnow(),
            pipeline_id="skip3",
            trigger_id="_manual",
            status=PipelineRunStatus.PENDING,
            reason="api",
        )
    )

    with patch.object(executor, "_spawn_worker", side_effect=_noop_spawn) as spawn_mock, patch(
        "plombery.orchestrator.executor._send_pipeline_event"
    ):
        # pipeline_run is non-None → manual path → guard is bypassed.
        await execute_pipeline(
            pipe, trigger=None, pipeline_run=manual_run, apply_task_timing=False
        )

    spawn_mock.assert_called_once()  # manual run proceeded despite busy pipeline
    statuses = [r.status for r in list_pipeline_runs(pipeline_id="skip3")]
    assert PipelineRunStatus.SKIPPED.value not in statuses
