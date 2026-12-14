from datetime import timezone
import subprocess
from typing import Optional, Sequence

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse

from plombery.database.schemas import PipelineRun
from plombery.exceptions import InvalidDataPath
from plombery.orchestrator.data_storage import (
    delete_run_data,
    get_task_run_data_file,
    read_logs_file,
)
from plombery.database.repository import (
    list_pipeline_runs,
    get_pipeline_run,
    update_pipeline_run,
    clear_finished_runs,
)
from plombery.schemas import PipelineRunStatus, PipelineType
from plombery.orchestrator import orchestrator
from plombery.orchestrator.executor import _on_pipeline_status_changed, utcnow


class JSONLResponse(Response):
    media_type = "application/jsonl"


def _serialize_run(pipeline_run) -> PipelineRun:
    """Serialize an ORM run row for the API.

    An active run's ``duration`` column is only written at task boundaries
    (run start, each task_result, terminal status), so mid-task it holds a
    frozen snapshot. Recompute it as now - start_time so a page refresh
    doesn't re-anchor the frontend Timer to a stale elapsed value. Finished
    runs keep their authoritative stored duration."""
    run = PipelineRun.model_validate(pipeline_run)

    if run.status in (PipelineRunStatus.PENDING, PipelineRunStatus.RUNNING):
        start = run.start_time
        if start.tzinfo is None:
            # SQLite hands back naive datetimes; they were stored as UTC.
            start = start.replace(tzinfo=timezone.utc)
        run.duration = (utcnow() - start).total_seconds() * 1000

    return run


router = APIRouter(
    prefix="/runs",
    tags=["Runs"],
)


@router.get("/")
def list_runs(
    pipeline_id: Optional[str] = None,
    trigger_id: Optional[str] = None,
) -> Sequence[PipelineRun]:
    return [
        _serialize_run(run)
        for run in list_pipeline_runs(pipeline_id=pipeline_id, trigger_id=trigger_id)
    ]


@router.delete("/")
def clear_runs():
    """Delete every finished run (completed/failed/cancelled) — its DB row and
    its on-disk data (logs + task outputs). Active (pending/running) runs are
    preserved."""
    run_ids = clear_finished_runs()
    for rid in run_ids:
        try:
            delete_run_data(rid)
        except Exception:
            # Best-effort disk cleanup; the DB row is already gone.
            pass
    return {"deleted": len(run_ids)}


@router.get("/{run_id}")
def get_run(run_id: int) -> PipelineRun:
    if not (pipeline_run := get_pipeline_run(run_id)):
        raise HTTPException(404, f"The pipeline run {run_id} doesn't exist")

    return _serialize_run(pipeline_run)


@router.get("/{run_id}/logs", response_class=JSONLResponse)
def get_run_logs(run_id: int):
    try:
        logs = read_logs_file(run_id)
    except InvalidDataPath:
        raise HTTPException(status_code=400, detail="Invalid run ID")

    return Response(content=logs, media_type="application/jsonl")


@router.get("/{run_id}/data/{task}")
def get_run_data(run_id: int, task: str):
    try:
        data_file = get_task_run_data_file(run_id, task)
    except InvalidDataPath:
        raise HTTPException(status_code=400, detail="Invalid run or task ID")

    if not data_file.exists():
        raise HTTPException(status_code=404, detail="Task has no data")

    return FileResponse(path=data_file, filename=f"run-{run_id}-{task}-data.json")


@router.post("/{run_id}/stop")
async def stop_run(run_id: int) -> PipelineRun:
    pipeline_run = get_pipeline_run(run_id)
    if pipeline_run is None:
        raise HTTPException(404, f"The pipeline run {run_id} doesn't exist")

    if pipeline_run.status not in (
        PipelineRunStatus.PENDING.value,
        PipelineRunStatus.RUNNING.value,
    ):
        raise HTTPException(409, f"Run {run_id} is already finished")

    try:
        killed = await orchestrator.stop_run_process(run_id)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "终止进程失败，请查看服务进程状态后重试") from exc
    if not killed:
        # PENDING run whose worker subprocess hasn't been spawned yet (or a
        # RUNNING run we're not tracking in this process). Finalise directly:
        # mark CANCELLED, emit run-update, and notify. The supervisor checks
        # the cancelled_runs flag before spawning and will skip the run.
        pipeline = orchestrator.get_pipeline(pipeline_run.pipeline_id)
        if (pipeline and pipeline.pipeline_type == PipelineType.SERVICE
                and pipeline_run.status == PipelineRunStatus.RUNNING):
            raise HTTPException(409, "当前调度进程未持有该服务实例，无法确认停止")
        orchestrator.cancelled_runs.add(run_id)
        if pipeline is not None:
            _on_pipeline_status_changed(pipeline, pipeline_run, PipelineRunStatus.CANCELLED)
        else:
            update_pipeline_run(pipeline_run, utcnow(), PipelineRunStatus.CANCELLED)

    # Re-read the freshest row to return.
    refreshed = get_pipeline_run(run_id)
    return refreshed
