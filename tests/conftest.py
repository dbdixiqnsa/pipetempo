from typing import Generator
import asyncio
import os
from pathlib import Path

import pytest

from plombery import _Plombery
from plombery.config import settings
from plombery.orchestrator import orchestrator


@pytest.fixture
def app():
    plombery_app = _Plombery()
    yield plombery_app


@pytest.fixture(autouse=True)
def set_cwd(tmp_path: Path):
    # Redirect plombery's data dir to the per-test tmp_path so run data/logs
    # (and uploaded pipelines) don't accumulate across test runs. These paths
    # are cached at module import time, so they must be reset here per test.
    settings.data_path = tmp_path
    from plombery.orchestrator import data_storage

    data_storage._base_data_path = (tmp_path / ".data").absolute()
    try:
        from plombery.upload_manager import storage as _upload_storage

        _upload_storage._upload_base = (tmp_path / "uploaded_pipelines").absolute()
    except ImportError:
        # upload_manager.storage doesn't exist until Task 5.
        pass
    print(f"CWD = {tmp_path}")
    os.chdir(tmp_path)
    yield tmp_path


@pytest.fixture(autouse=True)
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


def _reset_scheduler(orch):
    """Shut down a running scheduler and replace it with a fresh, unstarted one.

    A scheduler started on one test's event loop can't be reused after that loop
    closes, and start() would raise SchedulerAlreadyRunningError on its stale
    state — so each test gets a clean instance.
    """
    try:
        if orch.scheduler.running:
            orch.scheduler.shutdown(wait=False)
    except Exception:
        pass
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    orch.scheduler = AsyncIOScheduler()


@pytest.fixture(autouse=True)
def reset_orchestrator():
    """Reset the module-level orchestrator (registry + scheduler) between tests."""
    _reset_scheduler(orchestrator)
    orchestrator._all_pipelines.clear()
    orchestrator._all_triggers.clear()
    orchestrator._running_subprocesses.clear()
    orchestrator.cancelled_runs.clear()
    yield
    _reset_scheduler(orchestrator)
    orchestrator._all_pipelines.clear()
    orchestrator._all_triggers.clear()
    orchestrator._running_subprocesses.clear()
    orchestrator.cancelled_runs.clear()


@pytest.fixture(autouse=True)
def normal_host_load(monkeypatch):
    # Resource tests supply their own readings; other tests must not depend
    # on the CPU and memory pressure of the developer machine or CI runner.
    from plombery.orchestrator.resources import Pressure, Usage, resource_guard, MIB

    monkeypatch.setattr(resource_guard.sampler, "sample", lambda: Usage(10, 40, 8192 * MIB))
    monkeypatch.setattr(resource_guard, "pressure", Pressure())


@pytest.fixture(autouse=True)
def clean_db_tables():
    """The shared in-memory SQLite DB persists across the whole session, so
    composite-pipeline / scheduling rows leak between tests (and would be
    reloaded by reload_all_pipelines on the next startup). Ensure the tables
    exist and clear them before every test. pipeline_runs is intentionally left
    (some tests assert on run-id sequences)."""
    from plombery.database import models
    from plombery.database.base import SessionLocal
    from plombery.database.operations import setup_database

    setup_database()  # create_all is idempotent under TESTING=true
    with SessionLocal() as db:
        db.query(models.PipelineStage).delete()
        db.query(models.PipelineDefinition).delete()
        db.query(models.TaskTiming).delete()
        db.query(models.PipelineSchedule).delete()
        db.query(models.ScriptScheduleCursor).delete()
        db.query(models.PipelineRun).filter_by(status="queued").delete()
        db.commit()
    yield
