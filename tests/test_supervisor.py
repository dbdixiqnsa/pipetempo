import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from plombery.orchestrator import executor
from plombery.orchestrator.executor import execute_pipeline
from plombery.database.repository import create_pipeline_run
from plombery.pipeline.pipeline import Pipeline
from plombery.pipeline.task import Task
from plombery.schemas import PipelineRunStatus


async def _task_ok(prev=None, params=None):
    return {"ok": True}


def _stub_worker_script():
    """A tiny script that emits a fixed protocol sequence then exits 0.
    It does NOT touch any DB, so it works under the in-memory test DB."""
    return (
        "import json, sys\n"
        "def w(m): sys.stdout.write(json.dumps(m)+'\\n'); sys.stdout.flush()\n"
        "w({'type':'task_result','run_id':777,'task_id':'a','duration':1.0,'has_output':True,'status':'completed'})\n"
        "w({'type':'status','run_id':777,'status':'completed'})\n"
        "w({'type':'done','run_id':777})\n"
    )


def _make_run(run_id, pipeline_id="sv"):
    return SimpleNamespace(
        id=run_id, pipeline_id=pipeline_id, trigger_id="_manual",
        status=PipelineRunStatus.PENDING, start_time=executor.utcnow(),
        duration=0, tasks_run=[], input_params=None, reason="api",
    )


@pytest.mark.asyncio
async def test_supervisor_translates_worker_messages_and_finalises(reset_orchestrator, clean_db_tables):
    pipe = Pipeline(id="sv", tasks=[Task(id="a", run=_task_ok)])
    from plombery.orchestrator import orchestrator
    orchestrator.register_pipeline(pipe)
    run = _make_run(777)

    def fake_spawn(pipeline, pipeline_run, params, apply_task_timing):
        return subprocess.Popen(
            [sys.executable, "-c", _stub_worker_script()],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )

    with patch.object(executor, "_spawn_worker", side_effect=fake_spawn), patch(
        "plombery.orchestrator.executor._on_pipeline_status_changed"
    ) as status_mock, patch(
        "plombery.orchestrator.executor.update_pipeline_run"
    ) as update_mock, patch(
        "plombery.orchestrator.executor.run_all_coroutines"
    ):
        await execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False)

    statuses = [c.args[-1] for c in status_mock.call_args_list]
    assert PipelineRunStatus.RUNNING in statuses   # supervisor set RUNNING before spawn
    assert PipelineRunStatus.COMPLETED in statuses  # terminal from worker
    assert update_mock.called                       # task_result persisted as progress


@pytest.mark.asyncio
async def test_supervisor_marks_cancelled_when_worker_killed_without_terminal_status(reset_orchestrator, clean_db_tables):
    pipe = Pipeline(id="sv2", tasks=[Task(id="a", run=_task_ok)])
    from plombery.orchestrator import orchestrator
    orchestrator.register_pipeline(pipe)
    run = _make_run(888, pipeline_id="sv2")

    def fake_spawn(pipeline, pipeline_run, params, apply_task_timing):
        return subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )

    with patch.object(executor, "_spawn_worker", side_effect=fake_spawn), patch(
        "plombery.orchestrator.executor._on_pipeline_status_changed"
    ) as status_mock, patch(
        "plombery.orchestrator.executor.update_pipeline_run"
    ), patch("plombery.orchestrator.executor.run_all_coroutines"):
        async def stop_soon():
            await asyncio.sleep(0.3)
            orchestrator.request_stop(888)

        await asyncio.gather(
            execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False),
            stop_soon(),
        )

    statuses = [c.args[-1] for c in status_mock.call_args_list]
    assert PipelineRunStatus.CANCELLED in statuses


@pytest.mark.asyncio
async def test_supervisor_marks_failed_when_spawn_raises(reset_orchestrator, clean_db_tables):
    pipe = Pipeline(id="sv3", tasks=[Task(id="a", run=_task_ok)])
    from plombery.orchestrator import orchestrator
    orchestrator.register_pipeline(pipe)
    run = _make_run(333, pipeline_id="sv3")

    def failing_spawn(pipeline, pipeline_run, params, apply_task_timing):
        raise OSError("spawn refused")

    with patch.object(executor, "_spawn_worker", side_effect=failing_spawn), patch(
        "plombery.orchestrator.executor._on_pipeline_status_changed"
    ) as status_mock, patch(
        "plombery.orchestrator.executor.update_pipeline_run"
    ), patch("plombery.orchestrator.executor.run_all_coroutines"):
        with pytest.raises(OSError):
            await execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False)

    statuses = [c.args[-1] for c in status_mock.call_args_list]
    assert PipelineRunStatus.RUNNING in statuses   # set before the failed spawn
    assert PipelineRunStatus.FAILED in statuses     # finalised by the except handler


@pytest.mark.asyncio
async def test_supervisor_does_not_refinalise_when_endpoint_already_cancelled(reset_orchestrator, clean_db_tables):
    """Stop arrives in the spawn->register window: the endpoint finalises
    CANCELLED (DB), the supervisor's post-register check kills the worker, but
    the supervisor must NOT emit CANCELLED a second time."""
    from plombery.database.repository import get_pipeline_run, update_pipeline_run
    from plombery.database.schemas import PipelineRunCreate
    from plombery.orchestrator import orchestrator

    pipe = Pipeline(id="sv4", tasks=[Task(id="a", run=_task_ok)])
    orchestrator.register_pipeline(pipe)
    # A REAL DB row so the supervisor's get_pipeline_run dedup sees CANCELLED.
    run = create_pipeline_run(
        PipelineRunCreate(
            start_time=executor.utcnow(),
            pipeline_id="sv4",
            trigger_id="_manual",
            status=PipelineRunStatus.RUNNING,
            input_params=None,
            reason="api",
        )
    )

    def spawn_then_endpoint_finalises(pipeline, pipeline_run, params, apply_task_timing):
        proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )
        # Simulate the endpoint's `not killed` branch finalising CANCELLED
        # during the spawn->register window. Uses the REAL repository fn
        # (imported directly) so the DB row actually becomes CANCELLED.
        update_pipeline_run(pipeline_run, executor.utcnow(), PipelineRunStatus.CANCELLED)
        orchestrator.cancelled_runs.add(pipeline_run.id)
        return proc

    with patch.object(executor, "_spawn_worker", side_effect=spawn_then_endpoint_finalises), patch(
        "plombery.orchestrator.executor._on_pipeline_status_changed"
    ) as status_mock, patch(
        "plombery.orchestrator.executor.update_pipeline_run"
    ), patch("plombery.orchestrator.executor.run_all_coroutines"):
        await execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False)

    statuses = [c.args[-1] for c in status_mock.call_args_list]
    assert PipelineRunStatus.RUNNING in statuses      # supervisor set RUNNING before spawn
    assert PipelineRunStatus.CANCELLED not in statuses  # supervisor did NOT re-finalise (endpoint did)
    # And the DB row is CANCELLED (the endpoint's finalisation survives).
    fresh = get_pipeline_run(run.id)
    assert fresh is not None and fresh.status == PipelineRunStatus.CANCELLED.value


@pytest.mark.asyncio
async def test_supervisor_relays_log_lines_to_socketio(reset_orchestrator, clean_db_tables):
    pipe = Pipeline(id="sv5", tasks=[Task(id="a", run=_task_ok)])
    from plombery.orchestrator import orchestrator
    orchestrator.register_pipeline(pipe)
    run = _make_run(555, pipeline_id="sv5")

    log_line = '{"level":"INFO","message":"hi","timestamp":"2026-06-30T00:00:00.000Z","pipeline":"sv5","task":"a"}'

    def spawn_log_then_done(pipeline, pipeline_run, params, apply_task_timing):
        script = (
            "import json, sys\n"
            "def w(m): sys.stdout.write(json.dumps(m)+'\\n'); sys.stdout.flush()\n"
            f"w({{'type':'log','run_id':555,'line':{json.dumps(log_line)}}})\n"
            "w({'type':'status','run_id':555,'status':'completed'})\n"
            "w({'type':'done','run_id':555})\n"
        )
        return subprocess.Popen(
            [sys.executable, "-c", script],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )

    with patch.object(executor, "_spawn_worker", side_effect=spawn_log_then_done), patch(
        "plombery.orchestrator.executor._on_pipeline_status_changed"
    ), patch("plombery.orchestrator.executor.update_pipeline_run"), patch.object(
        executor.sio, "emit", new_callable=AsyncMock
    ) as emit:
        await execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False)
    emit.assert_awaited_once_with("logs.555", log_line)


@pytest.mark.asyncio
async def test_supervisor_persists_worker_error_to_run_logs(reset_orchestrator, clean_db_tables):
    """A worker that dies BEFORE executor.run() (stage import crash, DB open
    failure, ...) reports {type: error, message, traceback}. The supervisor
    must finalise FAILED AND persist the worker's message/traceback into the
    run's logs.jsonl -- otherwise the run page shows a bare FAILED with an
    empty log area and the cause is undiscoverable anywhere in the UI."""
    from plombery.orchestrator.data_storage import read_logs_file

    pipe = Pipeline(id="sv7", tasks=[Task(id="a", run=_task_ok)])
    from plombery.orchestrator import orchestrator
    orchestrator.register_pipeline(pipe)
    run = _make_run(999, pipeline_id="sv7")

    def spawn_error_worker(pipeline, pipeline_run, params, apply_task_timing):
        script = (
            "import json, sys\n"
            "sys.stdout.write(json.dumps({'type':'error','run_id':999,"
            "'message':'boom: stage import failed',"
            "'traceback':'Traceback (most recent call last):\\nValueError: x'})+'\\n')\n"
            "sys.stdout.flush()\n"
        )
        return subprocess.Popen(
            [sys.executable, "-c", script],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )

    with patch.object(executor, "_spawn_worker", side_effect=spawn_error_worker), patch(
        "plombery.orchestrator.executor._on_pipeline_status_changed"
    ) as status_mock, patch(
        "plombery.orchestrator.executor.update_pipeline_run"
    ), patch("plombery.orchestrator.executor.run_all_coroutines"):
        await execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False)

    statuses = [c.args[-1] for c in status_mock.call_args_list]
    assert PipelineRunStatus.FAILED in statuses

    logs = read_logs_file(999)
    assert logs, "run logs.jsonl is empty -- the worker error was swallowed"
    assert "boom: stage import failed" in logs
    assert "ValueError: x" in logs


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="SelectorEventLoop lacks asyncio subprocess transport only on Windows",
)
def test_supervisor_works_under_selector_event_loop(reset_orchestrator, clean_db_tables):
    """Regression: uvicorn runs the server on a SelectorEventLoop on Windows
    when reload/workers is enabled, and that loop doesn't implement asyncio
    subprocess transports (NotImplementedError). The supervisor must spawn the
    worker via subprocess.Popen — not asyncio.create_subprocess_exec — so it
    works under any event loop."""
    pipe = Pipeline(id="sv6", tasks=[Task(id="a", run=_task_ok)])
    from plombery.orchestrator import orchestrator
    orchestrator.register_pipeline(pipe)
    run = _make_run(666, pipeline_id="sv6")

    def fake_spawn(pipeline, pipeline_run, params, apply_task_timing):
        return subprocess.Popen(
            [sys.executable, "-c", _stub_worker_script()],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1,
        )

    async def _drive():
        with patch.object(executor, "_spawn_worker", side_effect=fake_spawn), patch(
            "plombery.orchestrator.executor._on_pipeline_status_changed"
        ) as status_mock, patch(
            "plombery.orchestrator.executor.update_pipeline_run"
        ), patch("plombery.orchestrator.executor.run_all_coroutines"):
            await execute_pipeline(pipe, pipeline_run=run, apply_task_timing=False)
        return status_mock

    loop = asyncio.SelectorEventLoop()
    try:
        status_mock = loop.run_until_complete(_drive())
    finally:
        loop.close()

    statuses = [c.args[-1] for c in status_mock.call_args_list]
    assert PipelineRunStatus.COMPLETED in statuses
