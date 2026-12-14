from fastapi.testclient import TestClient

from plombery.api import app
from plombery.database.repository import (
    clear_finished_runs,
    create_pipeline_run,
    get_pipeline_run,
)
from plombery.database.schemas import PipelineRunCreate
from plombery.orchestrator.data_storage import get_task_run_data_file, store_task_output
from plombery.orchestrator.executor import utcnow
from plombery.schemas import PipelineRunStatus

client = TestClient(app)


def _make_run(status, pipeline_id="p"):
    return create_pipeline_run(
        PipelineRunCreate(
            start_time=utcnow(),
            pipeline_id=pipeline_id,
            trigger_id="_manual",
            status=status,
            input_params=None,
            reason="test",
        )
    )


def test_clear_finished_runs_preserves_active(clean_db_tables):
    finished = _make_run(PipelineRunStatus.COMPLETED)
    failed = _make_run(PipelineRunStatus.FAILED)
    cancelled = _make_run(PipelineRunStatus.CANCELLED)
    running = _make_run(PipelineRunStatus.RUNNING)
    pending = _make_run(PipelineRunStatus.PENDING)

    deleted = clear_finished_runs()

    # The shared in-memory DB may carry finished runs from other tests, so my
    # three finished runs must be a SUBSET of what got deleted.
    assert {finished.id, failed.id, cancelled.id} <= set(deleted)
    assert get_pipeline_run(finished.id) is None
    assert get_pipeline_run(failed.id) is None
    assert get_pipeline_run(cancelled.id) is None
    # active runs preserved
    assert get_pipeline_run(running.id) is not None
    assert get_pipeline_run(pending.id) is not None


def test_clear_runs_endpoint_deletes_disk_and_keeps_active(clean_db_tables):
    finished = _make_run(PipelineRunStatus.COMPLETED)
    running = _make_run(PipelineRunStatus.RUNNING)
    # Write a task-output file for the finished run so we can assert disk cleanup.
    store_task_output(finished.id, "stage_1", {"x": 1})
    finished_file = get_task_run_data_file(finished.id, "stage_1")
    assert finished_file.exists()

    response = client.delete("/api/runs/")

    assert response.status_code == 200
    # Other finished runs may exist in the shared DB; only assert >= 1 plus the
    # specific finished run is gone.
    assert response.json()["deleted"] >= 1
    # DB: finished gone, running kept
    assert get_pipeline_run(finished.id) is None
    assert get_pipeline_run(running.id) is not None
    # Disk: the finished run's output file is gone
    assert not finished_file.exists()
