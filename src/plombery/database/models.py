from typing import List, Optional

from sqlalchemy import BigInteger, Boolean, Column, Float, Index, Integer, String, UniqueConstraint

from plombery.database.base import Base
from plombery.database.type_helpers import AwareDateTime, PydanticType
from plombery.schemas import TaskRun


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = (Index("ix_pipeline_runs_dispatch", "status", "scheduled_for", "id"),)

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(String, index=True)
    trigger_id = Column(String)
    status = Column(String, index=True)
    scheduled_for = Column(AwareDateTime, nullable=True)
    start_time = Column(AwareDateTime)
    duration = Column(BigInteger, default=0)
    tasks_run = Column(PydanticType(List[TaskRun]), default=list)
    input_params = Column(PydanticType(Optional[dict]), default=None)
    reason = Column(String, default=None)


class ScriptScheduleCursor(Base):
    __tablename__ = "script_schedule_cursors"

    pipeline_id = Column(String, primary_key=True)
    trigger_id = Column(String, primary_key=True)
    schedule = Column(String, nullable=False)
    next_fire_time = Column(AwareDateTime)


class PipelineSchedule(Base):
    __tablename__ = "pipeline_schedules"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(String, index=True, nullable=False)
    trigger_id = Column(String, nullable=False)  # user slug; becomes Trigger.id / run.trigger_id
    trigger_type = Column(String, nullable=False)  # "date" | "interval" | "cron" | "daily"
    config = Column(PydanticType(dict), nullable=False)
    paused = Column(Boolean, default=False, nullable=False)
    next_fire_time = Column(AwareDateTime, nullable=True)
    created_at = Column(AwareDateTime, nullable=True)
    updated_at = Column(AwareDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("pipeline_id", "trigger_id", name="uq_pipeline_schedule_pid_tid"),
    )


class TaskTiming(Base):
    __tablename__ = "task_timing"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(String, index=True, nullable=False)
    task_id = Column(String, nullable=False)
    delay_seconds = Column(Float, nullable=True)
    start_at = Column(AwareDateTime, nullable=True)
    enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(AwareDateTime, nullable=True)
    updated_at = Column(AwareDateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("pipeline_id", "task_id", name="uq_task_timing_pid_tid"),
    )


class PipelineDefinition(Base):
    """A UI-created pipeline shell: metadata plus an ordered list of uploaded
    stage scripts (PipelineStage rows). The runnable `Pipeline` object is
    assembled from its stages at runtime by
    `upload_manager.rebuild_composite_pipeline`. Replaces the old
    "one uploaded file = one pipeline (register_pipeline)" model."""

    __tablename__ = "pipeline_definitions"

    id = Column(String, primary_key=True)  # user-chosen slug
    pipeline_type = Column(String, nullable=False, server_default="script")
    name = Column(String, nullable=True)
    description = Column(String, nullable=True)
    created_at = Column(AwareDateTime, nullable=True)
    updated_at = Column(AwareDateTime, nullable=True)


class PipelineStage(Base):
    """One uploaded stage script within a PipelineDefinition. Each script defines
    exactly one ``@task``. At assembly time its ``Task.id`` is the stable
    ``stage_<id>`` (derived from this row's primary key) so task-timing and
    output associations survive drag-and-drop reordering -- only ``order_index``
    changes, never the stage id."""

    __tablename__ = "pipeline_stages"

    id = Column(Integer, primary_key=True, index=True)
    pipeline_id = Column(String, index=True, nullable=False)
    order_index = Column(Integer, nullable=False)
    task_name = Column(String, nullable=False)  # @task function name (display)
    note = Column(String, nullable=True)  # optional user remark
    stored_filename = Column(String, nullable=False)
    original_filename = Column(String, nullable=False)
    module_name = Column(String, nullable=False)
    content_sha256 = Column(String, nullable=False)
    status = Column(String, nullable=False, default="ok")  # "ok" | "error"
    last_error = Column(String, nullable=True)
    uploaded_at = Column(AwareDateTime, nullable=True)
