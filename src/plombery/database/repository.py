from typing import List, Optional
from datetime import datetime, timezone

from plombery.schemas import PipelineRunStatus, PipelineType

from .base import SessionLocal
from .schemas import PipelineRunCreate
from . import models


def create_pipeline_run(data: PipelineRunCreate):
    with SessionLocal() as db:
        db.expire_on_commit = False

        created_model = models.PipelineRun(**data.model_dump())
        db.add(created_model)
        db.commit()
        db.refresh(created_model)
    return created_model


def update_pipeline_run(
    pipeline_run: models.PipelineRun, end_time: datetime, status: PipelineRunStatus
):
    if (
        status == PipelineRunStatus.RUNNING
        and pipeline_run.status == PipelineRunStatus.PENDING
        and getattr(pipeline_run, "scheduled_for", None) is not None
    ):
        pipeline_run.start_time = end_time
    pipeline_run.duration = (end_time - pipeline_run.start_time).total_seconds() * 1000
    pipeline_run.status = status.value
    with SessionLocal() as db:

        db.query(models.PipelineRun).filter(
            models.PipelineRun.id == pipeline_run.id
        ).update(
            dict(
                start_time=pipeline_run.start_time,
                duration=pipeline_run.duration,
                status=pipeline_run.status,
                tasks_run=pipeline_run.tasks_run,
            )
        )
        db.commit()


def list_pipeline_runs(
    pipeline_id: Optional[str] = None, trigger_id: Optional[str] = None
):
    filters = []
    if pipeline_id:
        filters.append(models.PipelineRun.pipeline_id == pipeline_id)
    if trigger_id:
        filters.append(models.PipelineRun.trigger_id == trigger_id)

    with SessionLocal() as db:
        db.expire_on_commit = False

        pipeline_runs: List[models.PipelineRun] = (
            db.query(models.PipelineRun)
            .filter(*filters)
            .order_by(models.PipelineRun.id.desc())
            .limit(30)
            .all()
        )

    return pipeline_runs


def get_pipeline_run(pipeline_run_id: int) -> Optional[models.PipelineRun]:
    with SessionLocal() as db:

        pipeline_run: Optional[models.PipelineRun] = db.query(models.PipelineRun).get(
            pipeline_run_id
        )

    return pipeline_run


def get_latest_pipeline_run(pipeline_id, trigger_id):
    with SessionLocal() as db:

        pipeline_run: models.PipelineRun = (
            db.query(models.PipelineRun)
            .filter(
                models.PipelineRun.pipeline_id == pipeline_id,
                models.PipelineRun.trigger_id == trigger_id,
            )
            .order_by(models.PipelineRun.id.desc())
            .first()
        )

    return pipeline_run


def _active_runs(db, pipeline_id: Optional[str]):
    query = db.query(models.PipelineRun).filter(
        models.PipelineRun.status.in_([PipelineRunStatus.PENDING, PipelineRunStatus.RUNNING]),
    )
    if pipeline_id is not None:
        query = query.filter(models.PipelineRun.pipeline_id == pipeline_id)
    return query


def count_active_runs(pipeline_id: Optional[str] = None) -> int:
    """Count PENDING/RUNNING runs for a pipeline (used to block delete/replace)."""
    with SessionLocal() as db:
        return _active_runs(db, pipeline_id).count()


def get_active_run(pipeline_id: str):
    with SessionLocal() as db:
        return _active_runs(db, pipeline_id).order_by(models.PipelineRun.id.desc()).first()


def list_unstarted_scripts(pipeline_ids):
    """Read committed occurrences once at startup, before new fires are processed."""
    run = models.PipelineRun
    with SessionLocal() as db:
        return (
            db.query(run)
            .filter(
                run.status == PipelineRunStatus.PENDING,
                run.scheduled_for.isnot(None),
                run.pipeline_id.in_(pipeline_ids),
            )
            .order_by(run.scheduled_for, run.id)
            .all()
        )


def delete_pipeline_runs(pipeline_id: str) -> List[int]:
    """Delete all PipelineRun rows for a pipeline; return their ids (for disk cleanup)."""
    with SessionLocal() as db:
        run_ids = [
            r.id
            for r in db.query(models.PipelineRun)
            .filter(models.PipelineRun.pipeline_id == pipeline_id)
            .all()
        ]
        db.query(models.PipelineRun).filter(
            models.PipelineRun.pipeline_id == pipeline_id
        ).delete()
        db.commit()
        return run_ids


def clear_finished_runs() -> List[int]:
    """Delete every finished PipelineRun row (completed / failed / cancelled / skipped),
    preserving pending/running. Returns the deleted run ids (for disk cleanup)."""
    finished_statuses = [
        PipelineRunStatus.COMPLETED.value,
        PipelineRunStatus.FAILED.value,
        PipelineRunStatus.CANCELLED.value,
        PipelineRunStatus.SKIPPED.value,
    ]
    with SessionLocal() as db:
        run_ids = [
            r.id
            for r in db.query(models.PipelineRun)
            .filter(models.PipelineRun.status.in_(finished_statuses))
            .all()
        ]
        db.query(models.PipelineRun).filter(
            models.PipelineRun.status.in_(finished_statuses)
        ).delete(synchronize_session=False)
        db.commit()
        return run_ids


# ---- Pipeline schedules ----


def create_pipeline_schedule(
    *,
    pipeline_id: str,
    trigger_id: str,
    trigger_type: str,
    config: dict,
    paused: bool = False,
    script_cursor: Optional[dict] = None,
):
    """Insert a new PipelineSchedule row. Callers are responsible for ensuring the
    (pipeline_id, trigger_id) pair is unique; the table has a unique constraint
    that will raise on collision."""
    with SessionLocal() as db:
        db.expire_on_commit = False
        now = datetime.now(timezone.utc)
        row = models.PipelineSchedule(
            pipeline_id=pipeline_id,
            trigger_id=trigger_id,
            trigger_type=trigger_type,
            config=config,
            paused=paused,
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        if script_cursor is not None:
            db.add(models.ScriptScheduleCursor(
                pipeline_id=pipeline_id, trigger_id=trigger_id, **script_cursor
            ))
        db.commit()
        db.refresh(row)
    return row


def list_pipeline_schedules(pipeline_id: str):
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.PipelineSchedule)
            .filter(models.PipelineSchedule.pipeline_id == pipeline_id)
            .order_by(models.PipelineSchedule.id.asc())
            .all()
        )


def get_pipeline_schedule(pipeline_id: str, trigger_id: str):
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.PipelineSchedule)
            .filter(
                models.PipelineSchedule.pipeline_id == pipeline_id,
                models.PipelineSchedule.trigger_id == trigger_id,
            )
            .first()
        )


def update_pipeline_schedule(pipeline_id: str, trigger_id: str, patch: dict, script_cursor=None):
    """Patch a schedule row. Only keys present in `patch` with non-None values
    are applied; `updated_at` is always refreshed."""
    with SessionLocal() as db:
        db.expire_on_commit = False
        row = (
            db.query(models.PipelineSchedule)
            .filter(
                models.PipelineSchedule.pipeline_id == pipeline_id,
                models.PipelineSchedule.trigger_id == trigger_id,
            )
            .first()
        )
        if row is None:
            return None
        if any(getattr(row, k) != v for k, v in patch.items() if v is not None):
            db.query(models.ScriptScheduleCursor).filter_by(
                pipeline_id=pipeline_id, trigger_id=trigger_id
            ).delete()
            if script_cursor is not None:
                db.add(models.ScriptScheduleCursor(
                    pipeline_id=pipeline_id, trigger_id=trigger_id, **script_cursor
                ))
        for key, value in patch.items():
            if value is not None and hasattr(row, key):
                setattr(row, key, value)
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        return row


def delete_pipeline_schedule(pipeline_id: str, trigger_id: str) -> bool:
    """Delete one schedule; return True if a row was removed."""
    with SessionLocal() as db:
        row = (
            db.query(models.PipelineSchedule)
            .filter(
                models.PipelineSchedule.pipeline_id == pipeline_id,
                models.PipelineSchedule.trigger_id == trigger_id,
            )
            .first()
        )
        if row is None:
            return False
        db.query(models.ScriptScheduleCursor).filter_by(
            pipeline_id=pipeline_id, trigger_id=trigger_id
        ).delete()
        db.delete(row)
        db.commit()
        return True


def delete_pipeline_schedules(pipeline_id: str) -> None:
    """Delete all schedules for a pipeline (used on pipeline delete/replace)."""
    with SessionLocal() as db:
        db.query(models.ScriptScheduleCursor).filter_by(pipeline_id=pipeline_id).delete()
        db.query(models.PipelineSchedule).filter(
            models.PipelineSchedule.pipeline_id == pipeline_id
        ).delete()
        db.commit()


def list_pipeline_schedule_pipeline_ids():
    """Distinct pipeline_ids that have at least one schedule (for startup registration)."""
    with SessionLocal() as db:
        rows = db.query(models.PipelineSchedule.pipeline_id).distinct().all()
        return [r[0] for r in rows]


# ---- Task timing ----


def set_task_timing(pipeline_id: str, items: list) -> None:
    """Replace-all semantics: delete existing rows for pipeline_id, then insert
    the provided list. Orphan rows for tasks no longer present are dropped."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.expire_on_commit = False
        db.query(models.TaskTiming).filter(
            models.TaskTiming.pipeline_id == pipeline_id
        ).delete()
        for it in items:
            start_at = it.get("start_at")
            if start_at is not None:
                if isinstance(start_at, str):
                    start_at = datetime.fromisoformat(start_at)
                if start_at.tzinfo is None:
                    start_at = start_at.replace(tzinfo=timezone.utc)
                else:
                    start_at = start_at.astimezone(timezone.utc)
            row = models.TaskTiming(
                pipeline_id=pipeline_id,
                task_id=it["task_id"],
                delay_seconds=it.get("delay_seconds"),
                start_at=start_at,
                enabled=it.get("enabled", True),
                created_at=now,
                updated_at=now,
            )
            db.add(row)
        db.commit()


def list_task_timing(pipeline_id: str):
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.TaskTiming)
            .filter(models.TaskTiming.pipeline_id == pipeline_id)
            .order_by(models.TaskTiming.id.asc())
            .all()
        )


def delete_task_timing(pipeline_id: str) -> None:
    with SessionLocal() as db:
        db.query(models.TaskTiming).filter(
            models.TaskTiming.pipeline_id == pipeline_id
        ).delete()
        db.commit()


# ---- Pipeline definitions (UI-created composite pipelines) ----


def create_pipeline_definition(
    *, id: str, name: Optional[str] = None, description: Optional[str] = None,
    pipeline_type: PipelineType = PipelineType.SCRIPT,
):
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.expire_on_commit = False
        row = models.PipelineDefinition(
            id=id, name=name, description=description, pipeline_type=pipeline_type,
            created_at=now, updated_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def get_pipeline_definition(pipeline_id: str):
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.PipelineDefinition)
            .filter(models.PipelineDefinition.id == pipeline_id)
            .first()
        )


def list_pipeline_definitions():
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.PipelineDefinition)
            .order_by(models.PipelineDefinition.created_at.asc())
            .all()
        )


def update_pipeline_definition(pipeline_id: str, patch: dict):
    with SessionLocal() as db:
        db.expire_on_commit = False
        row = (
            db.query(models.PipelineDefinition)
            .filter(models.PipelineDefinition.id == pipeline_id)
            .first()
        )
        if row is None:
            return None
        if "pipeline_type" in patch and row.pipeline_type != patch["pipeline_type"]:
            db.query(models.ScriptScheduleCursor).filter_by(pipeline_id=pipeline_id).delete()
        for key, value in patch.items():
            if hasattr(row, key):
                setattr(row, key, value)
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
        return row


def delete_pipeline_definition(pipeline_id: str) -> bool:
    with SessionLocal() as db:
        row = (
            db.query(models.PipelineDefinition)
            .filter(models.PipelineDefinition.id == pipeline_id)
            .first()
        )
        if row is None:
            return False
        db.delete(row)
        db.commit()
        return True


# ---- Pipeline stages (uploaded @task scripts) ----


def add_stage(
    *,
    pipeline_id: str,
    order_index: int,
    task_name: str,
    note: Optional[str] = None,
    stored_filename: str,
    original_filename: str,
    module_name: str,
    content_sha256: str,
    status: str = "ok",
    last_error: Optional[str] = None,
):
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        db.expire_on_commit = False
        row = models.PipelineStage(
            pipeline_id=pipeline_id,
            order_index=order_index,
            task_name=task_name,
            note=note,
            stored_filename=stored_filename,
            original_filename=original_filename,
            module_name=module_name,
            content_sha256=content_sha256,
            status=status,
            last_error=last_error,
            uploaded_at=now,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def list_stages(pipeline_id: str):
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.PipelineStage)
            .filter(models.PipelineStage.pipeline_id == pipeline_id)
            .order_by(models.PipelineStage.order_index.asc(), models.PipelineStage.id.asc())
            .all()
        )


def get_stage(stage_id: int):
    with SessionLocal() as db:
        db.expire_on_commit = False
        return (
            db.query(models.PipelineStage)
            .filter(models.PipelineStage.id == stage_id)
            .first()
        )


def update_stage(stage_id: int, patch: dict):
    with SessionLocal() as db:
        db.expire_on_commit = False
        row = (
            db.query(models.PipelineStage)
            .filter(models.PipelineStage.id == stage_id)
            .first()
        )
        if row is None:
            return None
        for key, value in patch.items():
            if hasattr(row, key):
                setattr(row, key, value)
        db.commit()
        db.refresh(row)
        return row


def delete_stage(stage_id: int) -> Optional[str]:
    """Delete a stage row; return its pipeline_id so the caller can rebuild."""
    with SessionLocal() as db:
        row = (
            db.query(models.PipelineStage)
            .filter(models.PipelineStage.id == stage_id)
            .first()
        )
        if row is None:
            return None
        pipeline_id = row.pipeline_id
        db.delete(row)
        db.commit()
        return pipeline_id


def delete_stages(pipeline_id: str) -> None:
    with SessionLocal() as db:
        db.query(models.PipelineStage).filter(
            models.PipelineStage.pipeline_id == pipeline_id
        ).delete()
        db.commit()


def next_stage_order(pipeline_id: str) -> int:
    """Next order_index for a new stage (max + 1, or 0 if pipeline is empty)."""
    with SessionLocal() as db:
        latest = (
            db.query(models.PipelineStage)
            .filter(models.PipelineStage.pipeline_id == pipeline_id)
            .order_by(models.PipelineStage.order_index.desc())
            .first()
        )
        return (latest.order_index + 1) if latest else 0


def reorder_stages(pipeline_id: str, ordered_stage_ids: list) -> None:
    """Assign order_index = position for each stage id, in the given order.
    Only stages that belong to the pipeline are touched; unknown ids are
    ignored. All updates commit in one transaction so reads never see a
    partially-reordered list."""
    with SessionLocal() as db:
        rows = {
            r.id: r
            for r in db.query(models.PipelineStage)
            .filter(models.PipelineStage.pipeline_id == pipeline_id)
            .all()
        }
        for position, stage_id in enumerate(ordered_stage_ids):
            row = rows.get(stage_id)
            if row is not None:
                row.order_index = position
        db.commit()
