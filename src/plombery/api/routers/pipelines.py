import re
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ValidationError

from plombery.config import settings
from plombery.database import repository
from plombery.database.schemas import (
    PipelineRun,
    PipelineDefinitionCreate,
    PipelineDefinitionUpdate,
    PipelineScheduleCreate,
    PipelineScheduleUpdate,
    PipelineSchedule,
    ReorderStages,
    StageUpdate,
    TaskTimingSet,
)
from plombery.orchestrator import ServiceStartConflict, orchestrator, run_pipeline_now
from plombery.orchestrator.script_schedule import new_cursor
from plombery.schemas import PipelineType
from plombery.pipeline.pipeline import Pipeline
from plombery.pipeline.trigger import Trigger
from plombery.scheduling.triggers import build_aps_trigger, ScheduleConfigError
from plombery.scheduling.timing import validate_task_timing, TaskTimingError
from plombery.scheduling.service import (
    validate_schedule_id,
    add_schedule_job,
    remove_schedule_job,
    build_synthetic_triggers,
    ScheduleError,
)
from plombery.upload_manager import (
    UploadConflictError,
    UploadNotFoundError,
    add_stage as do_add_stage,
    create_pipeline as do_create_pipeline,
    delete_pipeline as do_delete_pipeline,
    delete_stage as do_delete_stage,
    reorder_stages as do_reorder_stages,
    stage_task_id,
    update_pipeline as do_update_pipeline,
    update_stage as do_update_stage,
)
from plombery.upload_manager.loader import UploadValidationError

_FILENAME_PATTERN = re.compile(r"^[\w.\- ]{1,255}\.py$")



router = APIRouter(prefix="/pipelines", tags=["Pipelines"])


def _populate_next_fire_time(pipeline: Pipeline) -> None:
    for trigger in pipeline.triggers:
        if not trigger.schedule:
            continue

        job = orchestrator.get_job(pipeline.id, trigger.id)
        trigger.next_fire_time = getattr(job, "next_run_time", None)


def _serialize_pipeline(pipeline: Pipeline):
    """Merge synthetic (UI-schedule) triggers, populate next fire times, encode."""
    merged = pipeline.model_copy(
        update={"triggers": list(pipeline.triggers) + build_synthetic_triggers(pipeline)}
    )
    _populate_next_fire_time(merged)
    result = jsonable_encoder(merged, custom_encoder=Trigger.Config.json_encoders)
    if pipeline.pipeline_type == PipelineType.SERVICE:
        run = repository.get_active_run(pipeline.id)
        result["active_run"] = None
        if run:
            result["active_run"] = {
                "id": run.id,
                "trigger_id": run.trigger_id,
                "status": "stopping" if orchestrator.is_cancelled(run.id) else run.status,
            }
    return result


@router.get("/", response_model=None, description="List all the registered pipelines")
def list_pipelines():
    pipelines = list(orchestrator.pipelines.values())
    return [
        _serialize_pipeline(p) for p in pipelines
    ]


@router.post("/", response_model=None, status_code=201, description="Create a new pipeline")
def create_pipeline(body: PipelineDefinitionCreate):
    try:
        pipeline = do_create_pipeline(**body.model_dump())
    except UploadValidationError as exc:
        raise HTTPException(422, str(exc))
    except UploadConflictError as exc:
        raise HTTPException(409, str(exc))
    return _serialize_pipeline(pipeline)


@router.get("/{pipeline_id}", response_model=None, description="Get a single pipeline")
def get_pipeline(pipeline_id: str):
    if not (pipeline := orchestrator.get_pipeline(pipeline_id)):
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")
    return _serialize_pipeline(pipeline)


@router.patch("/{pipeline_id}", response_model=None)
def update_pipeline(pipeline_id: str, body: PipelineDefinitionUpdate):
    try:
        pipeline = do_update_pipeline(pipeline_id, **body.model_dump(exclude_unset=True))
    except UploadNotFoundError:
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")
    except UploadConflictError as exc:
        raise HTTPException(409, str(exc))
    return _serialize_pipeline(pipeline)


@router.get(
    "/{pipeline_id}/input-schema",
    description="Get the JSON schema of the input parameters for a pipeline",
)
def get_pipeline_input_schema(pipeline_id: str):
    if not (pipeline := orchestrator.get_pipeline(pipeline_id)):
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")

    return pipeline.params.model_json_schema() if pipeline.params else dict()


class PipelineRunInput(BaseModel):
    trigger_id: Optional[str] = None
    params: Optional[Dict[str, Any]] = None
    reason: str = "api"
    apply_task_timing: bool = True


@router.post("/{pipeline_id}/run")
async def run_pipeline(pipeline_id: str, body: PipelineRunInput) -> PipelineRun:
    if not (pipeline := orchestrator.get_pipeline(pipeline_id)):
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")

    trigger = None
    if body.trigger_id:
        triggers = [
            trigger for trigger in pipeline.triggers if trigger.id == body.trigger_id
        ]

        if len(triggers) == 0:
            raise HTTPException(
                status_code=404, detail=f"Trigger {body.trigger_id} not found"
            )

        trigger = triggers[0]

    elif pipeline.params:
        try:
            pipeline.params.model_validate(body.params)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors())
    try:
        return await run_pipeline_now(
            pipeline,
            trigger=trigger,
            params=None if trigger else body.params,
            reason=body.reason,
            apply_task_timing=body.apply_task_timing,
        )
    except ServiceStartConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/{pipeline_id}", status_code=204)
def delete_pipeline(pipeline_id: str):
    try:
        do_delete_pipeline(pipeline_id)
    except UploadNotFoundError:
        raise HTTPException(
            404, f"The pipeline with ID {pipeline_id} doesn't exist or is not uploaded"
        )
    except UploadConflictError as exc:
        raise HTTPException(409, str(exc))
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Stages (uploaded @task scripts)
# ---------------------------------------------------------------------------


def _serialize_stage(stage) -> dict:
    return {
        "id": stage.id,
        "pipeline_id": stage.pipeline_id,
        "order_index": stage.order_index,
        "task_id": stage_task_id(stage.id),
        "task_name": stage.task_name,
        "note": stage.note,
        "original_filename": stage.original_filename,
        "status": stage.status,
        "last_error": stage.last_error,
        "uploaded_at": stage.uploaded_at,
    }


@router.get("/{pipeline_id}/stages")
def list_stages(pipeline_id: str):
    if orchestrator.get_pipeline(pipeline_id) is None:
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")
    return [_serialize_stage(s) for s in repository.list_stages(pipeline_id)]


@router.post("/{pipeline_id}/stages", status_code=201)
async def upload_stage(
    pipeline_id: str,
    request: Request,
    file: UploadFile = File(...),
    note: Optional[str] = Form(default=None),
):
    max_size = settings.max_upload_size
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError:
        content_length = 0
    if content_length and content_length > max_size:
        raise HTTPException(413, "Uploaded file exceeds the maximum allowed size")

    original = file.filename or "uploaded.py"
    if not _FILENAME_PATTERN.match(original):
        raise HTTPException(422, "Invalid filename")

    raw = await file.read()
    if len(raw) > max_size:
        raise HTTPException(413, "Uploaded file exceeds the maximum allowed size")
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(422, "File is not valid UTF-8 text")

    try:
        stage = do_add_stage(pipeline_id, source, original, note=note)
    except UploadNotFoundError:
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")
    except UploadValidationError as exc:
        raise HTTPException(422, str(exc))
    except UploadConflictError as exc:
        raise HTTPException(409, str(exc))

    return _serialize_stage(stage)


@router.patch("/{pipeline_id}/stages/{stage_id}")
def update_stage(pipeline_id: str, stage_id: int, body: StageUpdate):
    try:
        stage = do_update_stage(pipeline_id, stage_id, note=body.note)
    except UploadNotFoundError:
        raise HTTPException(404, "Stage not found")
    return _serialize_stage(stage)


@router.delete("/{pipeline_id}/stages/{stage_id}", status_code=204)
def delete_stage(pipeline_id: str, stage_id: int):
    try:
        do_delete_stage(pipeline_id, stage_id)
    except UploadNotFoundError:
        raise HTTPException(404, "Stage not found")
    except UploadConflictError as exc:
        raise HTTPException(409, str(exc))
    return Response(status_code=204)


@router.post("/{pipeline_id}/stages/reorder")
def reorder_stages(pipeline_id: str, body: ReorderStages):
    if orchestrator.get_pipeline(pipeline_id) is None:
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")
    try:
        do_reorder_stages(pipeline_id, body.order)
    except UploadValidationError as exc:
        raise HTTPException(422, str(exc))
    except UploadConflictError as exc:
        raise HTTPException(409, str(exc))
    return [_serialize_stage(s) for s in repository.list_stages(pipeline_id)]


# ---------------------------------------------------------------------------
# Schedules (pipeline-level start / recurring triggers)
# ---------------------------------------------------------------------------


def _require_pipeline(pipeline_id: str):
    pipeline = orchestrator.get_pipeline(pipeline_id)
    if not pipeline:
        raise HTTPException(404, f"The pipeline with ID {pipeline_id} doesn't exist")
    return pipeline


@router.get("/{pipeline_id}/schedules")
def list_schedules(pipeline_id: str):
    _require_pipeline(pipeline_id)
    rows = repository.list_pipeline_schedules(pipeline_id)
    out = []
    for row in rows:
        data = PipelineSchedule.model_validate(row).model_dump()
        job = orchestrator.get_job(pipeline_id, row.trigger_id)
        data["next_fire_time"] = (job.next_run_time if job else None)
        out.append(data)
    return out


@router.post("/{pipeline_id}/schedules", status_code=201)
def create_schedule(pipeline_id: str, body: PipelineScheduleCreate):
    pipeline = _require_pipeline(pipeline_id)
    try:
        validate_schedule_id(pipeline, body.trigger_id)
        schedule = build_aps_trigger(body.trigger_type, body.config)
    except (ScheduleError, ScheduleConfigError) as exc:
        raise HTTPException(422, str(exc))

    with orchestrator.mutations():
        row = repository.create_pipeline_schedule(
            pipeline_id=pipeline_id, trigger_id=body.trigger_id, trigger_type=body.trigger_type,
            config=body.config, paused=body.paused,
            script_cursor=new_cursor(pipeline, schedule, body.paused),
        )
        try:
            add_schedule_job(pipeline, row)
        except Exception:
            repository.delete_pipeline_schedule(pipeline_id, body.trigger_id)
            raise HTTPException(500, "调度作业注册失败,已回滚")
    return PipelineSchedule.model_validate(row).model_dump()


@router.patch("/{pipeline_id}/schedules/{trigger_id}")
def update_schedule(pipeline_id: str, trigger_id: str, body: PipelineScheduleUpdate):
    pipeline = _require_pipeline(pipeline_id)
    row = repository.get_pipeline_schedule(pipeline_id, trigger_id)
    if row is None:
        raise HTTPException(404, f"Schedule {trigger_id} not found")

    merged_type = body.trigger_type if body.trigger_type is not None else row.trigger_type
    merged_config = body.config if body.config is not None else row.config
    try:
        schedule = build_aps_trigger(merged_type, merged_config)
    except ScheduleConfigError as exc:
        raise HTTPException(422, str(exc))

    patch = {}
    if body.trigger_type is not None:
        patch["trigger_type"] = body.trigger_type
    if body.config is not None:
        patch["config"] = body.config
    if body.paused is not None:
        patch["paused"] = body.paused
    with orchestrator.mutations():
        resumed = row.paused and merged_config == row.config and merged_type == row.trigger_type
        cursor = new_cursor(pipeline, schedule, patch.get("paused", row.paused), resumed=resumed)
        updated = repository.update_pipeline_schedule(pipeline_id, trigger_id, patch, cursor)
        remove_schedule_job(pipeline_id, trigger_id)
        if updated and not updated.paused:
            add_schedule_job(pipeline, updated)
    return PipelineSchedule.model_validate(updated).model_dump()


@router.delete("/{pipeline_id}/schedules/{trigger_id}", status_code=204)
def delete_schedule(pipeline_id: str, trigger_id: str):
    _require_pipeline(pipeline_id)
    with orchestrator.mutations():
        removed = repository.delete_pipeline_schedule(pipeline_id, trigger_id)
        if not removed:
            raise HTTPException(404, f"Schedule {trigger_id} not found")
        remove_schedule_job(pipeline_id, trigger_id)
    return None


# ---------------------------------------------------------------------------
# Per-stage timing
# ---------------------------------------------------------------------------


def _task_timing_dicts(pipeline) -> list:
    known = {t.id for t in pipeline.tasks}
    return [
        {
            "task_id": r.task_id,
            "delay_seconds": r.delay_seconds,
            "start_at": r.start_at,
            "enabled": r.enabled,
        }
        for r in repository.list_task_timing(pipeline.id)
        if r.task_id in known
    ]


@router.get("/{pipeline_id}/task-timing")
def get_task_timing(pipeline_id: str):
    return _task_timing_dicts(_require_pipeline(pipeline_id))


@router.put("/{pipeline_id}/task-timing")
def put_task_timing(pipeline_id: str, body: TaskTimingSet):
    pipeline = _require_pipeline(pipeline_id)
    try:
        validate_task_timing(pipeline, [it.model_dump() for it in body.items])
    except TaskTimingError as exc:
        raise HTTPException(422, str(exc))
    repository.set_task_timing(pipeline_id, [it.model_dump() for it in body.items])
    return _task_timing_dicts(pipeline)
