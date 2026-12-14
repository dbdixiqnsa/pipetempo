"""End-to-end: real ``plombery.worker`` subprocess + file DB + hard kill via the API.

The default in-memory test DB (``sqlite:///file:plombery_test?mode=memory&...``)
lives in the *test process's* memory and cannot be opened by the worker
SUBPROCESS. This module's ``file_db`` fixture swaps the engine to a temp FILE
sqlite so both processes read the same database, and restores the in-memory
engine on teardown so nothing leaks into the rest of the suite.
"""
import asyncio
import os
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from plombery.api import app
from plombery.config import settings
from plombery.database import base, models, operations, repository
from plombery.database.base import Base
from plombery.upload_manager import add_stage, create_pipeline

# A sync task that blocks long enough to be stopped mid-flight. The worker runs
# each @task via asyncio.to_thread, so a blocking time.sleep keeps the worker
# alive (and CPU-idle) until proc.kill() arrives.
LONG_SYNC_STAGE = """
from plombery import task
import time


@task
def long_running():
    time.sleep(120)
    return {"done": True}
"""


def test_overlapping_scripts_start_under_pressure_after_restart(file_db, monkeypatch, tmp_path):
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from plombery.database.schemas import PipelineRunCreate
    from plombery.orchestrator import orchestrator
    from plombery.orchestrator.resources import MIB, Usage, resource_guard

    monkeypatch.setattr(resource_guard.sampler, "sample", lambda: Usage(90, 97, 8192 * MIB))
    release = tmp_path / "release"
    create_pipeline(id="queue-e2e")
    add_stage("queue-e2e", f"""
from plombery import task
from plombery.pipeline.context import run_context
from pathlib import Path
import time

@task
def record():
    run = run_context.get()
    marker = Path({str(tmp_path)!r}) / f"started-{{run.id}}"
    marker.write_text(run.scheduled_for.isoformat() if run.scheduled_for else "manual")
    while not Path({str(release)!r}).exists():
        time.sleep(0.05)
""", original_filename="record.py")

    url = "/api/pipelines/queue-e2e/schedules"

    def add_once(client, name, due):
        r = client.post(url, json={"trigger_id": name, "trigger_type": "date",
                                   "config": {"run_date": due.isoformat()}})
        assert r.status_code == 201, r.text

    with TestClient(app) as client:
        orchestrator.scheduler.pause()
        due = datetime.now(timezone.utc) + timedelta(seconds=0.5)
        add_once(client, "offline-1", due)
        add_once(client, "offline-2", due + timedelta(milliseconds=10))

    legacy = repository.create_pipeline_run(PipelineRunCreate(
        pipeline_id="queue-e2e", trigger_id="old-timer", status="queued",
        scheduled_for=due, start_time=due, reason="scheduled",
    ))
    time.sleep(max(0, (due - datetime.now(timezone.utc)).total_seconds()) + 0.05)
    monkeypatch.setattr(orchestrator, "scheduler", AsyncIOScheduler())
    orchestrator._all_pipelines.clear()
    orchestrator._all_triggers.clear()
    with TestClient(app) as client:
        assert client.get(f"/api/runs/{legacy.id}").json()["status"] == "cancelled"
        try:
            response = client.post("/api/pipelines/queue-e2e/run", json={})
            assert response.status_code == 200, response.text
            deadline = time.monotonic() + 30
            while len(list(tmp_path.glob("started-*"))) < 3:
                assert time.monotonic() < deadline, client.get("/api/runs/").json()
                time.sleep(0.05)
            assert {p.read_text() for p in tmp_path.glob("started-*")} == {
                "manual", due.isoformat(), (due + timedelta(milliseconds=10)).isoformat(),
            }
            assert client.get("/api/resources").json()["active_runs"] == 3
        finally:
            release.touch()
        deadline = time.monotonic() + 10
        while client.get("/api/resources").json()["active_runs"]:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        rows = client.get("/api/runs/", params={"pipeline_id": "queue-e2e"}).json()
        assert sorted(r["status"] for r in rows) == ["cancelled", "completed", "completed", "completed"]
        assert client.get("/api/resources").json()["queued_runs"] == 0


def test_resource_termination_reaps_worker_and_reports_failure(file_db, monkeypatch):
    from plombery.orchestrator.resources import TrackedWorker

    # Trigger a measured RSS breach without allocating a large buffer.
    monkeypatch.setattr(TrackedWorker, "inspect", lambda worker, high: worker.process.memory_budget + 1)
    create_pipeline(id="rss-limit")
    add_stage("rss-limit", LONG_SYNC_STAGE, original_filename="idle.py")
    with TestClient(app) as client:
        started = client.post("/api/pipelines/rss-limit/run", json={})
        assert started.status_code == 200, started.text
        url = f"/api/runs/{started.json()['id']}"
        deadline = time.monotonic() + 10
        while client.get(url).json()["status"] in ("pending", "running"):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert client.get(url).json()["status"] == "failed"
        import json
        messages = [json.loads(line)["message"] for line in client.get(url + "/logs").text.splitlines()]
        assert any("资源保护" in msg and "进程树" in msg for msg in messages)
        assert client.get("/api/resources").json()["active_runs"] == 0


def test_service_controls_the_listening_process_and_restarts(file_db):
    # The listener lives in a child process, as it would with a server launcher.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ready = file_db.parent / "listener-ready"
    listener = (
        "import socket, time; from pathlib import Path; s=socket.socket(); "
        f"s.bind(('127.0.0.1',{port})); s.listen(); "
        f"Path({str(ready)!r}).touch(); time.sleep(60)"
    )
    source = (
        "from plombery import task\nimport subprocess, sys\n"
        "@task\ndef serve():\n"
        f"    subprocess.run([sys.executable, '-c', {listener!r}], check=True)\n"
    )
    with TestClient(app) as client:
        url = "/api/pipelines/service-listener"
        body = {"id": "service-listener", "pipeline_type": "service"}
        assert client.post("/api/pipelines/", json=body).status_code == 201
        assert client.post(url + "/run", json={}).status_code == 409
        assert client.post(url + "/stages", files={"file": ("serve.py", source)}).status_code == 201
        for _ in range(2):
            with ThreadPoolExecutor(max_workers=2) as requests:
                starts = list(requests.map(lambda _: client.post(url + "/run", json={}), range(2)))
            assert sorted(r.status_code for r in starts) == [200, 409]
            start = next(r for r in starts if r.status_code == 200)
            run_id = start.json()["id"]
            assert client.patch(url, json={"pipeline_type": "script"}).status_code == 409
            assert client.get(url).json()["active_run"]["id"] == run_id
            try:
                deadline = time.monotonic() + 15
                while not ready.exists():
                    assert time.monotonic() < deadline, client.get(f"/api/runs/{run_id}/logs").text
                    time.sleep(0.05)
                ready.unlink()
                with socket.create_connection(("127.0.0.1", port), timeout=2):
                    pass
            finally:
                assert client.post(f"/api/runs/{run_id}/stop").status_code == 200
            deadline = time.monotonic() + 10
            while client.get(url).json()["active_run"] is not None:
                assert time.monotonic() < deadline
                time.sleep(0.05)
            assert client.get(f"/api/runs/{run_id}").json()["status"] == "cancelled"
            with socket.socket() as probe:
                assert probe.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture
def file_db(tmp_path, monkeypatch):
    """Redirect the engine to a temp file so the worker subprocess shares it.

    The autouse ``clean_db_tables`` / ``set_cwd`` / ``reset_orchestrator``
    fixtures run first (they have no explicit request ordering, and pytest
    orders higher-scoped/autouse fixtures before explicitly-requested ones of
    the same scope). By the time this fixture runs, ``settings.data_path`` is
    already the per-test ``tmp_path``; the worker receives that same path via
    ``--data-path`` and reconstructs the stage files under it. Pipeline/stage
    seeding happens in the test body (after this yield), so ``clean_db_tables``
    cannot wipe it.

    Every module that captured the in-memory engine/SessionLocal at import time
    is patched, and restored on teardown so the file engine never leaks into the
    rest of the session.
    """
    # The app.py entry point exports src/ for worker subprocesses. Pytest's
    # pythonpath option alone only updates the parent interpreter's sys.path.
    src = str(Path(__file__).resolve().parents[1] / "src")
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([src, os.environ.get("PYTHONPATH", "")]))
    db_file = tmp_path / "e2e.db"
    file_url = f"sqlite:///{db_file.as_posix()}"
    file_engine = create_engine(file_url, connect_args={"check_same_thread": False})
    file_session_factory = sessionmaker(
        autocommit=False, autoflush=False, bind=file_engine
    )

    # Capture originals for teardown.
    orig = {
        "settings_url": settings.database_url,
        "env_database_url": os.environ.get("DATABASE_URL"),
        "base_engine": base.engine,
        "base_SessionLocal": base.SessionLocal,
        "repository_SessionLocal": repository.SessionLocal,
        "operations_engine": operations.engine,
        "operations_SessionLocal": operations.SessionLocal,
    }

    # Patch every module that captured the in-memory engine/SessionLocal, AND
    # the env var (pytest-env seeds it for the whole session; the worker is a
    # subprocess that inherits + then overrides it in run_worker, but any
    # module in the TEST process reading os.environ directly must see the file).
    settings.database_url = file_url
    os.environ["DATABASE_URL"] = file_url
    base.engine = file_engine
    base.SessionLocal = file_session_factory
    repository.SessionLocal = file_session_factory
    operations.engine = file_engine
    operations.SessionLocal = file_session_factory

    Base.metadata.create_all(bind=file_engine)
    try:
        yield db_file
    finally:
        # Restore the in-memory engine/SessionLocal so subsequent tests see the
        # original shared session DB. Dispose the file engine to close its
        # connection (the worker opened its own connection to the same file;
        # that's reaped when proc.kill() lands).
        settings.database_url = orig["settings_url"]
        if orig["env_database_url"] is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = orig["env_database_url"]
        base.engine = orig["base_engine"]
        base.SessionLocal = orig["base_SessionLocal"]
        repository.SessionLocal = orig["repository_SessionLocal"]
        operations.engine = orig["operations_engine"]
        operations.SessionLocal = orig["operations_SessionLocal"]
        file_engine.dispose()


@pytest.mark.asyncio
async def test_stop_kills_real_worker_subprocess(file_db, reset_orchestrator):
    """Full chain: API POST /stop -> request_stop -> proc.kill() on a real
    ``plombery.worker`` subprocess that's blocked inside a composite-pipeline
    task. The supervisor's watchdog observes the kill and finalises CANCELLED,
    and the subprocess is reaped (unregistered)."""
    create_pipeline(id="e2e", name="E2E")
    add_stage("e2e", LONG_SYNC_STAGE, original_filename="long.py", note="long")

    from plombery.database.repository import create_pipeline_run, get_pipeline_run
    from plombery.database.schemas import PipelineRunCreate
    from plombery.orchestrator import orchestrator
    from plombery.orchestrator.executor import execute_pipeline, utcnow
    from plombery.schemas import PipelineRunStatus

    pipeline = orchestrator.get_pipeline("e2e")
    run = create_pipeline_run(
        PipelineRunCreate(
            start_time=utcnow(),
            pipeline_id="e2e",
            trigger_id="_manual",
            status=PipelineRunStatus.PENDING,
            input_params=None,
            reason="e2e",
        )
    )

    client = TestClient(app)

    async def run_pipeline():
        await execute_pipeline(pipeline, pipeline_run=run, apply_task_timing=False)

    task = asyncio.create_task(run_pipeline())
    try:
        # Wait for the worker to spawn and the supervisor to flip the run to
        # RUNNING (bounded; avoids a fixed sleep that flakes on slow machines).
        for _ in range(40):
            await asyncio.sleep(0.25)
            if get_pipeline_run(run.id).status == PipelineRunStatus.RUNNING.value:
                break

        response = client.post(f"/api/runs/{run.id}/stop")
        assert response.status_code == 200

        # The supervisor's watchdog polls proc.returncode every ~50ms; once it
        # sees the kill AND the cancelled flag, it cancels the stdout reader and
        # finalises CANCELLED. Wait up to ~10s (generous; Task 5 measured <1s).
        cancelled = False
        for _ in range(40):
            await asyncio.sleep(0.25)
            refreshed = get_pipeline_run(run.id)
            if refreshed.status == PipelineRunStatus.CANCELLED.value:
                cancelled = True
                break
        assert cancelled, "run was not cancelled within 10s"

        # Subprocess reaped (no longer registered).
        assert run.id not in orchestrator._running_subprocesses
    finally:
        if not task.done():
            orchestrator.request_stop(run.id)
            try:
                await asyncio.wait_for(task, timeout=5)
            except asyncio.TimeoutError:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
        else:
            # Surface any exception the supervisor task raised.
            task.result()
