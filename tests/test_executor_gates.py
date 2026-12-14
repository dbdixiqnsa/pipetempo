import asyncio
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

from plombery.orchestrator import executor
from plombery.orchestrator.executor import execute_pipeline, run
from plombery.orchestrator.sinks import RunSink
from plombery.pipeline.task import Task
from plombery.pipeline.pipeline import Pipeline
from plombery.schemas import PipelineRunStatus


class _Gate:
    def __init__(self, delay=None, start_at=None, enabled=True):
        self.delay_seconds = delay
        self.start_at = start_at
        self.enabled = enabled


async def _task_a(prev=None, params=None):
    return "A"


_received = []


async def _task_b(prev=None, params=None):
    _received.append(prev)
    return (prev or "") + "B"


def _no_db_pipeline_run():
    """A stand-in PipelineRun object that satisfies run() without touching the
    shared in-memory DB (avoids shifting autoincrement ids other tests rely on).
    Uses a large run id so the process-global `plombery.<id>` logger it creates
    cannot collide with hardcoded ids other tests assert on (e.g. test_logging's
    run #1)."""
    pr = MagicMock()
    pr.id = 9999
    pr.tasks_run = []
    pr.status = "running"
    pr.start_time = None
    pr.duration = 0
    return pr


def test_gate_delay_applied_and_data_flows():
    _received.clear()
    pipe = Pipeline(id="p", tasks=[Task(id="a", run=_task_a), Task(id="b", run=_task_b)])
    sleeps = []

    async def fake_sleep(secs):
        sleeps.append(secs)

    # Stub the DB/storage side effects of run() so this test stays isolated from
    # the shared in-memory SQLite DB (other tests assert on hardcoded run ids).
    with patch("plombery.orchestrator.executor.asyncio.sleep", new=fake_sleep), patch(
        "plombery.orchestrator.executor.store_task_output", return_value=True
    ), patch(
        "plombery.orchestrator.orchestrator.get_pipeline", return_value=pipe
    ):
        # Supplying pipeline_run skips _on_pipeline_start (no DB insert).
        asyncio.run(
            run(
                pipe,
                pipeline_run=_no_db_pipeline_run(),
                task_timings={"a": _Gate(delay=5)},
                sink=_RecordingSink(),
            )
        )
    assert 5 in sleeps
    assert _received == ["A"], "task B must receive task A's output through the gate"


def test_execute_pipeline_skips_when_pipeline_absent():
    # pipeline not registered -> execute_pipeline short-circuits at its tombstone
    pipe = Pipeline(id="ghost", tasks=[Task(id="a", run=_task_a)])
    # ensure get_pipeline returns None for "ghost"
    result = asyncio.run(execute_pipeline(pipe, apply_task_timing=False))
    assert result is None


def _run_with_gate(task_id, gate, pipe_id="p"):
    """Run a one-task pipeline under a timing gate, capturing every asyncio.sleep
    duration. Returns the list of sleeps. Stubs DB/storage side effects so the
    test stays isolated from the shared in-memory DB."""
    pipe = Pipeline(id=pipe_id, tasks=[Task(id=task_id, run=_task_a)])
    sleeps = []

    async def fake_sleep(secs):
        sleeps.append(secs)

    with patch("plombery.orchestrator.executor.asyncio.sleep", new=fake_sleep), patch(
        "plombery.orchestrator.executor.store_task_output", return_value=True
    ), patch(
        "plombery.orchestrator.orchestrator.get_pipeline", return_value=pipe
    ):
        asyncio.run(
            run(
                pipe,
                pipeline_run=_no_db_pipeline_run(),
                task_timings={task_id: gate},
                sink=_RecordingSink(),
            )
        )
    return sleeps


def test_gate_start_at_is_exclusive_over_delay():
    # Both start_at (future) and delay set -> start_at wins, delay is ignored.
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    sleeps = _run_with_gate("a", _Gate(delay=5, start_at=future))
    assert len(sleeps) == 1, sleeps  # exactly one sleep (for start_at)
    assert 5 not in sleeps  # delay value must not appear
    assert sleeps[0] > 3500  # roughly one hour (start_at wait)


def test_gate_past_start_at_waits_neither_start_at_nor_delay():
    # start_at in the past -> wait<0 -> no sleep. delay is ignored because
    # start_at is set (exclusive), so it must NOT sleep for delay either.
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    sleeps = _run_with_gate("a", _Gate(delay=5, start_at=past))
    assert sleeps == [], sleeps


def test_gate_delay_used_when_no_start_at():
    # No start_at -> the delay branch applies.
    sleeps = _run_with_gate("a", _Gate(delay=7))
    assert sleeps == [7], sleeps


class _RecordingSink(RunSink):
    def __init__(self):
        self.statuses = []
        self.task_ids = []

    def on_status(self, pipeline, pipeline_run, status):
        self.statuses.append(status)

    def on_task_result(self, pipeline, pipeline_run, task_run):
        self.task_ids.append(task_run.task_id)


def test_run_reports_status_and_task_results_via_sink():
    pipe = Pipeline(id="p", tasks=[Task(id="a", run=_task_a)])

    with patch("plombery.orchestrator.executor.store_task_output", return_value=True), patch(
        "plombery.orchestrator.orchestrator.get_pipeline", return_value=pipe
    ):
        sink = _RecordingSink()
        asyncio.run(run(pipe, pipeline_run=_no_db_pipeline_run(), sink=sink))

    assert sink.task_ids == ["a"]
    assert PipelineRunStatus.COMPLETED in sink.statuses
