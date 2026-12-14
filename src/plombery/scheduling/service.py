"""Schedule lifecycle: register/reschedule/remove APScheduler jobs from DB rows,
id validation, and synthetic-Trigger construction for API responses."""

import logging
from datetime import datetime, timezone

from apscheduler.triggers.date import DateTrigger
from sqlalchemy.exc import OperationalError, ProgrammingError

from plombery.constants import MANUAL_TRIGGER_ID
from plombery.database import repository
from plombery.orchestrator import orchestrator
from plombery.pipeline._utils import get_job_id
from plombery.pipeline.trigger import Trigger
from plombery.schemas import PipelineType
from plombery.scheduling.triggers import build_aps_trigger, ScheduleConfigError
from plombery.upload_manager.storage import is_valid_id

_logger = logging.getLogger(__name__)


class ScheduleError(ValueError):
    pass


def validate_schedule_id(pipeline, trigger_id: str) -> None:
    if trigger_id == MANUAL_TRIGGER_ID:
        raise ScheduleError(f"id {MANUAL_TRIGGER_ID!r} 是保留名")
    if not is_valid_id(trigger_id):
        raise ScheduleError("id 只能含字母、数字、下划线、短横线,且不能含 ':'")
    if any(t.id == trigger_id for t in pipeline.triggers):
        raise ScheduleError(f"id 与代码触发器 {trigger_id!r} 重名")
    if repository.get_pipeline_schedule(pipeline.id, trigger_id) is not None:
        raise ScheduleError(f"该流水线已有同名调度 {trigger_id!r}")


def _row_to_trigger(row) -> Trigger:
    schedule = build_aps_trigger(row.trigger_type, row.config)
    return Trigger(
        id=row.trigger_id,
        name=row.trigger_id,
        schedule=schedule,
        paused=row.paused,
        params=None,
        is_ui_schedule=True,
    )


def add_schedule_job(pipeline, row) -> None:
    """Register (or re-add) the APScheduler job for one schedule row, under the lock.
    A scheduled script uses a durable cursor; services retain a single instance."""

    if row.paused:
        return
    trigger = _row_to_trigger(row)

    # Services retain the existing one-shot restart policy.
    schedule = trigger.schedule
    if (pipeline.pipeline_type == PipelineType.SERVICE and isinstance(schedule, DateTrigger)
            and schedule.run_date <= datetime.now(timezone.utc)):
        _logger.info(
            "跳过过期的一次性调度 %s/%s (run_date=%s 已过),不重新注册作业",
            pipeline.id,
            row.trigger_id,
            schedule.run_date,
        )
        return

    job_id = get_job_id(pipeline.id, row.trigger_id)
    with orchestrator.mutations():
        if orchestrator.scheduler.get_job(job_id):
            orchestrator.scheduler.remove_job(job_id)
        orchestrator.bind_trigger(pipeline, trigger)


def remove_schedule_job(pipeline_id: str, trigger_id: str) -> None:
    with orchestrator.mutations():
        orchestrator.unbind_trigger(pipeline_id, trigger_id)


def rebind_pipeline_schedules(pipeline) -> None:
    """Re-add every unpaused schedule job for ``pipeline`` so it captures the
    current pipeline object.

    APScheduler jobs hold the pipeline object in their kwargs, so after a
    composite pipeline is rebuilt (stages added/removed/reordered) the old jobs
    would fire against a stale task list. Calling this rebinds them. ``add_job``
    is idempotent here (it removes any existing job for the id before adding).

    Runs under the caller's mutations lock (reentrant)."""
    rows = repository.list_pipeline_schedules(pipeline.id)
    for row in rows:
        if row.paused:
            continue
        try:
            add_schedule_job(pipeline, row)
        except ScheduleConfigError:
            continue


def register_all_schedules() -> None:
    """On startup: register a job for every unpaused schedule whose pipeline exists.
    Called BEFORE orchestrator.start(); APScheduler allows add_job while stopped."""
    for pipeline_id in set(repository.list_pipeline_schedule_pipeline_ids()):
        pipeline = orchestrator.get_pipeline(pipeline_id)
        if pipeline is None:
            rows = repository.list_pipeline_schedules(pipeline_id)
            if rows:
                _logger.warning(
                    "流水线 %s 未加载,跳过 %d 个调度(作业不会注册)",
                    pipeline_id,
                    len(rows),
                )
            continue
        for row in repository.list_pipeline_schedules(pipeline_id):
            try:
                add_schedule_job(pipeline, row)
            except ScheduleConfigError:
                # skip rows whose config is invalid (defensive; they were validated on write)
                continue


def build_synthetic_triggers(pipeline) -> list:
    """Build Trigger objects for all UI schedules of a pipeline (for API response merge).
    Sets next_fire_time from the live APScheduler job if present.

    Returns an empty list if the schedules table does not exist yet (e.g. the
    DB has not been initialized via setup_database, as in legacy tests that
    skip the FastAPI lifespan) — no table means no schedules."""
    try:
        rows = repository.list_pipeline_schedules(pipeline.id)
    except (OperationalError, ProgrammingError):
        # Table not created yet (e.g. tests without DB lifespan) -> no schedules.
        _logger.debug(
            "pipeline_schedules table unavailable for %s; returning no schedules",
            pipeline.id,
        )
        return []
    out = []
    for row in rows:
        try:
            trig = _row_to_trigger(row)
        except ScheduleConfigError:
            continue
        trig.is_ui_schedule = True
        job = orchestrator.get_job(pipeline.id, row.trigger_id)
        if job is not None:
            trig.next_fire_time = job.next_run_time
        else:
            trig.next_fire_time = row.next_fire_time
        out.append(trig)
    return out
