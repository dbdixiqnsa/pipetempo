"""Record and launch every due script occurrence, including missed fires."""

import logging
from datetime import timedelta, timezone

from apscheduler.triggers.date import DateTrigger

from plombery.database import base, models
from plombery.orchestrator import executor
from plombery.pipeline._utils import get_job_id
from plombery.schemas import PipelineRunStatus, PipelineType

logger = logging.getLogger(__name__)
_CATCH_UP_BATCH = 64


def first_fire(trigger, now):
    due = trigger.schedule.get_next_fire_time(None, now)
    # A legacy UI one-shot may already have executed before cursor tracking
    # existed. A persisted cursor, when present, takes precedence on restart.
    if trigger.is_ui_schedule and isinstance(trigger.schedule, DateTrigger) and due < now:
        return None
    return due.astimezone(timezone.utc) if due else None


def schedule_key(schedule):
    return schedule.run_date.isoformat() if isinstance(schedule, DateTrigger) else str(schedule)


def new_cursor(pipeline, schedule, paused, *, resumed=False):
    """Store the first occurrence in the same transaction as a UI schedule change."""
    if pipeline.pipeline_type != PipelineType.SCRIPT or paused:
        return None
    now = executor.utcnow()
    first = schedule.get_next_fire_time(None, now)
    if first is not None:
        first = first.astimezone(timezone.utc)
        if resumed and first < now:
            first = None
    return dict(schedule=schedule_key(schedule), next_fire_time=first)


def bind_cursor(pipeline, trigger, initial):
    signature = schedule_key(trigger.schedule)
    with base.SessionLocal() as db:
        cursor = db.get(models.ScriptScheduleCursor, (pipeline.id, trigger.id))
        if cursor is None:
            cursor = models.ScriptScheduleCursor(
                pipeline_id=pipeline.id, trigger_id=trigger.id, schedule=signature)
            db.add(cursor)
        elif cursor.schedule == signature:
            return cursor.next_fire_time
        cursor.schedule = signature
        cursor.next_fire_time = initial
        db.commit()
        return initial


def record_due(pipeline, trigger, now):
    """Commit each batch and its cursor in the same transaction."""
    with base.SessionLocal() as db:
        db.expire_on_commit = False
        cursor = db.get(models.ScriptScheduleCursor, (pipeline.id, trigger.id))
        if cursor is None:
            return [], None
        due = cursor.next_fire_time
        rows = []
        params = trigger.params.model_dump(mode="json") if trigger.params else None
        while due is not None and due <= now and len(rows) < _CATCH_UP_BATCH:
            row = models.PipelineRun(
                pipeline_id=pipeline.id, trigger_id=trigger.id, reason="scheduled",
                status=PipelineRunStatus.PENDING.value, input_params=params,
                scheduled_for=due, start_time=now,
            )
            rows.append(row)
            db.add(row)
            following = trigger.schedule.get_next_fire_time(due, due + timedelta(microseconds=1))
            if following is not None and following <= due:
                raise ValueError(f"调度 {pipeline.id}/{trigger.id} 未产生后续时刻")
            due = following.astimezone(timezone.utc) if following else None
        cursor.next_fire_time = due
        db.commit()
        return rows, due


def arm(scheduler, pipeline, trigger, due):
    """Only one wakeup is needed, even after a long outage."""
    jid = get_job_id(pipeline.id, trigger.id)
    if scheduler.get_job(jid):
        scheduler.remove_job(jid)
    if due is not None:
        scheduler.add_job(
            fire, DateTrigger(run_date=due), id=jid, name=jid, next_run_time=due,
            kwargs=dict(pipeline=pipeline, trigger=trigger),
            misfire_grace_time=None, max_instances=2,
        )


async def fire(pipeline, trigger):
    from plombery.orchestrator import orchestrator

    with orchestrator.mutations():
        jid = get_job_id(pipeline.id, trigger.id)
        if orchestrator.get_trigger_from_job_id(jid) is not trigger:
            return  # The schedule was removed or replaced after this wakeup.
        try:
            rows, due = record_due(pipeline, trigger, executor.utcnow())
        except Exception:
            logger.exception("登记定时脚本失败，将按保存的计划时刻重试")
            arm(orchestrator.scheduler, pipeline, trigger, executor.utcnow() + timedelta(seconds=1))
            return
        orchestrator.submit_scheduled_runs(rows)
        arm(orchestrator.scheduler, pipeline, trigger, due)
