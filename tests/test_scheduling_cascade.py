"""Integration tests: deleting a composite pipeline must cascade-clean its UI
schedules, task-timing rows, stages, disk files, and live APScheduler jobs.

A context-managed TestClient triggers FastAPI's lifespan startup
(setup_database -> create_all, then orchestrator.start), and the shared-cache
in-memory SQLite lets the AnyIO worker thread see the tables created during
startup.
"""
from fastapi.testclient import TestClient

from plombery.api import app as fastapi_app
from tests.upload_helpers import VALID_STAGE


def _create(client: TestClient, pid: str):
    r = client.post("/api/pipelines/", json={"id": pid})
    assert r.status_code == 201, r.text


def _add_stage(client: TestClient, pid: str):
    r = client.post(
        f"/api/pipelines/{pid}/stages",
        files={"file": ("s.py", VALID_STAGE.encode("utf-8"), "text/x-python")},
    )
    assert r.status_code == 201, r.text


def _add_schedule(client: TestClient, pid: str, trigger_id: str = "s1"):
    r = client.post(
        f"/api/pipelines/{pid}/schedules",
        json={
            "trigger_id": trigger_id,
            "trigger_type": "interval",
            "config": {"minutes": 5},
        },
    )
    assert r.status_code == 201, r.text


def _add_task_timing(client: TestClient, pid: str, task_id: str):
    r = client.put(
        f"/api/pipelines/{pid}/task-timing",
        json={"items": [{"task_id": task_id, "delay_seconds": 3}]},
    )
    assert r.status_code == 200, r.text


def _first_task_id(client: TestClient, pid: str) -> str:
    data = client.get(f"/api/pipelines/{pid}").json()
    tasks = data["tasks"]
    assert tasks, data
    return tasks[0]["id"]


def test_delete_pipeline_cleans_scheduling():
    with TestClient(fastapi_app) as client:
        pid = "p1"
        _create(client, pid)
        _add_stage(client, pid)
        _add_schedule(client, pid, "s1")
        _add_task_timing(client, pid, _first_task_id(client, pid))

        # sanity: both are present before delete
        assert len(client.get(f"/api/pipelines/{pid}/schedules").json()) == 1
        assert len(client.get(f"/api/pipelines/{pid}/task-timing").json()) == 1

        assert client.delete(f"/api/pipelines/{pid}").status_code == 204

        # pipeline is gone -> endpoints 404; assert emptiness at the repo layer.
        from plombery.database.repository import (
            list_pipeline_schedules,
            list_task_timing,
            list_stages,
        )

        assert list_pipeline_schedules(pid) == []
        assert list_task_timing(pid) == []
        assert list_stages(pid) == []


def test_delete_pipeline_removes_apscheduler_job():
    """The live APScheduler job must be removed on delete, not just the DB row."""
    from plombery.orchestrator import orchestrator
    from plombery.pipeline._utils import get_job_id

    with TestClient(fastapi_app) as client:
        pid = "p1"
        _create(client, pid)
        _add_stage(client, pid)
        _add_schedule(client, pid, "s1")

        job_id = get_job_id(pid, "s1")
        assert orchestrator.scheduler.get_job(job_id) is not None

        assert client.delete(f"/api/pipelines/{pid}").status_code == 204
        assert orchestrator.scheduler.get_job(job_id) is None
