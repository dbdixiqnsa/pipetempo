from fastapi.testclient import TestClient
import pytest

from plombery import _Plombery as Plombery
from plombery.api import app
from plombery.database.repository import create_pipeline_run
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator import orchestrator
from plombery.orchestrator.executor import utcnow
from plombery.pipeline.pipeline import Pipeline
from plombery.pipeline.task import Task
from plombery.schemas import PipelineRunStatus

client = TestClient(app)


async def _noop(prev=None, params=None):
    return None


def _make_run(status):
    return create_pipeline_run(
        PipelineRunCreate(
            start_time=utcnow(),
            pipeline_id="p",
            trigger_id="_manual",
            status=status,
            input_params=None,
            reason="test",
        )
    )


def test_stop_unknown_run_returns_404(app: Plombery):
    response = client.post("/api/runs/999999/stop")
    assert response.status_code == 404


def test_stop_completed_run_returns_409(app: Plombery):
    run = _make_run(PipelineRunStatus.COMPLETED)
    response = client.post(f"/api/runs/{run.id}/stop")
    assert response.status_code == 409


def test_stop_pending_run_marks_cancelled(app: Plombery):
    run = _make_run(PipelineRunStatus.PENDING)
    response = client.post(f"/api/runs/{run.id}/stop")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "cancelled"
    # double-stop is now terminal -> 409
    response2 = client.post(f"/api/runs/{run.id}/stop")
    assert response2.status_code == 409


def test_stop_pending_run_with_registered_pipeline_notifies(app: Plombery):
    # Register a trivial pipeline so the endpoint's _on_pipeline_status_changed
    # (emit + notify) branch fires instead of the bare-update fallback.
    pipe = Pipeline(id="regp", tasks=[Task(id="a", run=_noop)])
    orchestrator.register_pipeline(pipe)

    run = create_pipeline_run(
        PipelineRunCreate(
            start_time=utcnow(),
            pipeline_id="regp",
            trigger_id="_manual",
            status=PipelineRunStatus.PENDING,
            input_params=None,
            reason="test",
        )
    )
    try:
        response = client.post(f"/api/runs/{run.id}/stop")
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
    finally:
        orchestrator.unregister_pipeline("regp")


@pytest.mark.asyncio
async def test_stopped_service_cannot_be_resurrected_by_queued_job():
    from plombery.api.routers.runs import stop_run
    from plombery.database.repository import get_pipeline_run
    from plombery.orchestrator.executor import execute_pipeline

    pipe = Pipeline(id="p", tasks=[Task(id="a", run=_noop)], pipeline_type="service")
    orchestrator.register_pipeline(pipe)
    queued = _make_run(PipelineRunStatus.PENDING)
    await stop_run(queued.id)
    await execute_pipeline(pipe, pipeline_run=queued)
    assert get_pipeline_run(queued.id).status == "cancelled"
    assert queued.id not in orchestrator._running_subprocesses
