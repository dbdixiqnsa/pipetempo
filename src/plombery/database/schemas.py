from typing import List, Optional
from datetime import datetime

from pydantic import BaseModel, Field

from plombery.schemas import PipelineRunStatus, PipelineType, TaskRun


class PipelineRunBase(BaseModel):
    pipeline_id: str
    trigger_id: str
    status: PipelineRunStatus
    scheduled_for: Optional[datetime] = None
    start_time: datetime
    tasks_run: List[TaskRun] = Field(default_factory=list)
    input_params: Optional[dict] = None
    reason: Optional[str] = None

    class Config:
        from_attributes = True


class PipelineRun(PipelineRunBase):
    id: int
    duration: float


class PipelineRunCreate(PipelineRunBase):
    pass


class PipelineScheduleBase(BaseModel):
    pipeline_id: str
    trigger_id: str
    trigger_type: str
    config: dict
    paused: bool = False

    class Config:
        from_attributes = True


class PipelineScheduleCreate(BaseModel):
    """Body for POST /schedules."""
    trigger_id: str
    trigger_type: str
    config: dict
    paused: bool = False


class PipelineScheduleUpdate(BaseModel):
    """PATCH body — trigger_id is NOT editable (immutable)."""
    trigger_type: Optional[str] = None
    config: Optional[dict] = None
    paused: Optional[bool] = None


class PipelineSchedule(PipelineScheduleBase):
    id: int
    next_fire_time: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TaskTimingItem(BaseModel):
    task_id: str
    delay_seconds: Optional[float] = None
    start_at: Optional[datetime] = None
    enabled: bool = True


class TaskTimingSet(BaseModel):
    """Body for PUT /task-timing — full replacement."""
    items: list[TaskTimingItem]


# ---- Pipeline definitions + stages (UI-created composite pipelines) ----


class PipelineDefinitionCreate(BaseModel):
    """Body for POST /pipelines — create a new (initially empty) pipeline."""

    id: str
    pipeline_type: PipelineType = PipelineType.SCRIPT
    name: Optional[str] = None
    description: Optional[str] = None


class PipelineDefinitionUpdate(BaseModel):
    """Body for PATCH /pipelines/{id} — rename / re-describe."""

    name: Optional[str] = None
    pipeline_type: Optional[PipelineType] = None
    description: Optional[str] = None


class Stage(BaseModel):
    """A serialized stage row. ``task_id`` is derived (``stage_<id>``) and is the
    key used by task-timing and run output storage; it is stable across reorder."""

    id: int
    pipeline_id: str
    order_index: int
    task_id: str
    task_name: str
    note: Optional[str] = None
    original_filename: str
    status: str
    last_error: Optional[str] = None
    uploaded_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class StageUpdate(BaseModel):
    """Body for PATCH /pipelines/{id}/stages/{stage_id} — edit the note."""

    note: Optional[str] = None


class ReorderStages(BaseModel):
    """Body for POST /pipelines/{id}/stages/reorder — full ordered list of ids."""

    order: list[int]
