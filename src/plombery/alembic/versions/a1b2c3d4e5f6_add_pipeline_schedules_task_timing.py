"""add pipeline_schedules and task_timing

Revision ID: a1b2c3d4e5f6
Revises: c2a3cb9f639e
Create Date: 2026-06-23 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from plombery.database.type_helpers import AwareDateTime, PydanticType


revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "c2a3cb9f639e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pipeline_schedules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pipeline_id", sa.String(), nullable=False),
        sa.Column("trigger_id", sa.String(), nullable=False),
        sa.Column("trigger_type", sa.String(), nullable=False),
        sa.Column("config", PydanticType(dict), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
        sa.Column("next_fire_time", AwareDateTime(), nullable=True),
        sa.Column("created_at", AwareDateTime(), nullable=True),
        sa.Column("updated_at", AwareDateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pipeline_id", "trigger_id", name="uq_pipeline_schedule_pid_tid"),
    )
    op.create_index(op.f("ix_pipeline_schedules_id"), "pipeline_schedules", ["id"], unique=False)
    op.create_index(op.f("ix_pipeline_schedules_pipeline_id"), "pipeline_schedules", ["pipeline_id"], unique=False)

    op.create_table(
        "task_timing",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pipeline_id", sa.String(), nullable=False),
        sa.Column("task_id", sa.String(), nullable=False),
        sa.Column("delay_seconds", sa.Float(), nullable=True),
        sa.Column("start_at", AwareDateTime(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", AwareDateTime(), nullable=True),
        sa.Column("updated_at", AwareDateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("pipeline_id", "task_id", name="uq_task_timing_pid_tid"),
    )
    op.create_index(op.f("ix_task_timing_id"), "task_timing", ["id"], unique=False)
    op.create_index(op.f("ix_task_timing_pipeline_id"), "task_timing", ["pipeline_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_task_timing_pipeline_id"), table_name="task_timing")
    op.drop_index(op.f("ix_task_timing_id"), table_name="task_timing")
    op.drop_table("task_timing")
    op.drop_index(op.f("ix_pipeline_schedules_pipeline_id"), table_name="pipeline_schedules")
    op.drop_index(op.f("ix_pipeline_schedules_id"), table_name="pipeline_schedules")
    op.drop_table("pipeline_schedules")
