"""A RUNNING run's ``duration`` column is only written at task boundaries, so
mid-task it holds a frozen snapshot. The read API must recompute it as
now - start_time, otherwise a page refresh re-anchors the frontend Timer to a
stale value and the elapsed display jumps backwards."""

from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from plombery import _Plombery as Plombery
from plombery.api import app
from plombery.database.repository import create_pipeline_run, update_pipeline_run
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator.executor import utcnow
from plombery.schemas import PipelineRunStatus

client = TestClient(app)


def _make_running_run(pipeline_id: str, frozen_seconds: float):
    """Simulate a run mid-task: started 60s ago, with the duration column
    frozen at the last task boundary (the update_pipeline_run the supervisor
    does on each task_result message)."""
    start = utcnow() - timedelta(seconds=60)
    run = create_pipeline_run(
        PipelineRunCreate(
            start_time=start,
            pipeline_id=pipeline_id,
            trigger_id="_manual",
            status=PipelineRunStatus.RUNNING,
            input_params=None,
            reason="test",
        )
    )
    update_pipeline_run(
        run, start + timedelta(seconds=frozen_seconds), PipelineRunStatus.RUNNING
    )
    return run


def test_get_running_run_returns_live_duration(app: Plombery):
    run = _make_running_run(uuid4().hex, frozen_seconds=1.0)

    response = client.get(f"/api/runs/{run.id}")

    assert response.status_code == 200
    duration = response.json()["duration"]
    # Live value: ~60s since start, not the frozen 1000ms snapshot.
    assert 59_000 <= duration <= 61_000, f"expected live duration, got {duration}"


def test_list_running_runs_returns_live_duration(app: Plombery):
    run = _make_running_run(uuid4().hex, frozen_seconds=1.0)

    response = client.get(f"/api/runs/?pipeline_id={run.pipeline_id}")

    assert response.status_code == 200
    (listed,) = response.json()
    assert listed["id"] == run.id
    assert 59_000 <= listed["duration"] <= 61_000, (
        f"expected live duration, got {listed['duration']}"
    )


def test_get_finished_run_returns_stored_duration(app: Plombery):
    # A finished run's duration is authoritative; it must NOT be recomputed
    # from start_time (which would grow forever).
    start = utcnow() - timedelta(seconds=60)
    run = create_pipeline_run(
        PipelineRunCreate(
            start_time=start,
            pipeline_id=uuid4().hex,
            trigger_id="_manual",
            status=PipelineRunStatus.RUNNING,
            input_params=None,
            reason="test",
        )
    )
    update_pipeline_run(run, start + timedelta(seconds=5), PipelineRunStatus.COMPLETED)

    response = client.get(f"/api/runs/{run.id}")

    assert response.status_code == 200
    assert response.json()["duration"] == 5_000
