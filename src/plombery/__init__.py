from typing import List, Optional, Type
import logging
import os

from apscheduler.schedulers.base import SchedulerAlreadyRunningError
from pydantic import BaseModel

from .api import app
from .config import settings
from .database.operations import setup_database
from .logger import get_logger  # noqa F401
from .notifications import NotificationRule, notification_manager
from .orchestrator import orchestrator
from .orchestrator.resources import resource_guard
from .pipeline import task, Task  # noqa F401
from .pipeline.pipeline import Pipeline, Trigger  # noqa F401
from .schemas import PipelineRunStatus  # noqa F401
from ._version import __version__  # noqa F401
from .upload_manager import reload_all_pipelines

_logger = logging.getLogger(__name__)
_logger.setLevel(logging.INFO)
_logger.addHandler(logging.StreamHandler())


if os.getenv("DEBUG_APS"):
    logging.basicConfig()
    logging.getLogger("apscheduler").setLevel(logging.DEBUG)


class _Plombery:
    def __init__(self) -> None:
        self._apply_settings()

    def _apply_settings(self):
        for notification in settings.notifications or []:
            self.add_notification_rule(notification)

    def register_pipeline(self, pipeline: Pipeline):
        orchestrator.register_pipeline(pipeline)

    def add_notification_rule(self, notification: NotificationRule):
        notification_manager.register_rule(notification)

    def start(self):
        setup_database()

        # Reassemble previously created pipelines so they survive restart/reload.
        # Runs before orchestrator.start() so triggers are added in one batch,
        # matching how code-defined pipelines register at import time.
        try:
            reload_all_pipelines()
        except Exception:  # noqa: BLE001 - never block startup
            _logger.exception("Failed to reload pipelines")

        try:
            from plombery.scheduling.service import register_all_schedules
            register_all_schedules()
        except Exception:  # noqa: BLE001 - never block startup
            _logger.exception("Failed to register UI schedules")

        try:
            orchestrator.start()
        except SchedulerAlreadyRunningError:
            pass

    def stop(self):
        orchestrator.stop()


_plombery = _Plombery()


def _keep_access_log(record: logging.LogRecord) -> bool:
    args = record.args
    if record.levelno == logging.INFO and isinstance(args, tuple) and len(args) == 5:
        # Uvicorn passes (client, method, request target, HTTP version, status).
        _, method, target, _, status = args
        return (method, target, status) != ("HEAD", "/", 200)
    return True


@app.on_event("startup")
async def on_fastapi_start():
    _plombery.start()
    logging.getLogger("uvicorn.access").addFilter(_keep_access_log)
    resource_guard.start()


@app.on_event("shutdown")
async def on_fastapi_shutdown():
    try:
        if orchestrator.scheduler.running:
            orchestrator.scheduler.pause()
        await orchestrator.stop_workers()
    finally:
        logging.getLogger("uvicorn.access").removeFilter(_keep_access_log)
        await resource_guard.close()
        if orchestrator.scheduler.running:
            orchestrator.stop()


def get_app():
    return app


def register_pipeline(
    id: str,
    tasks: List[Task],
    name: Optional[str] = None,
    description: Optional[str] = None,
    params: Optional[Type[BaseModel]] = None,
    triggers: Optional[List[Trigger]] = None,
):
    pipeline = Pipeline(
        id=id,
        tasks=tasks,
        name=name,
        description=description,
        params=params,
        triggers=triggers or [],
    )

    _plombery.register_pipeline(pipeline)
