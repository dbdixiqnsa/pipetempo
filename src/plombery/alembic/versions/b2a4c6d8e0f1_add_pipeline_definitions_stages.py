"""add pipeline_definitions and pipeline_stages

Revision ID: b2a4c6d8e0f1
Revises: a1b2c3d4e5f6
Create Date: 2026-06-24 12:00:00.000000

Introduces the UI-created composite pipeline model: a pipeline definition
(metadata) owns an ordered list of uploaded stage scripts. Each script defines
exactly one @task and becomes one task in the assembled pipeline. This replaces
the legacy "one uploaded file = one pipeline via register_pipeline" model
(no DB tables are dropped here -- the old flow lived in a JSON manifest on disk).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from plombery.database.type_helpers import AwareDateTime


revision: str = "b2a4c6d8e0f1"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pipeline_definitions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_at", AwareDateTime(), nullable=True),
        sa.Column("updated_at", AwareDateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "pipeline_stages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("pipeline_id", sa.String(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("task_name", sa.String(), nullable=False),
        sa.Column("note", sa.String(), nullable=True),
        sa.Column("stored_filename", sa.String(), nullable=False),
        sa.Column("original_filename", sa.String(), nullable=False),
        sa.Column("module_name", sa.String(), nullable=False),
        sa.Column("content_sha256", sa.String(), nullable=False),
        sa.Column(
            "status", sa.String(), nullable=False, server_default="ok"
        ),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.Column("uploaded_at", AwareDateTime(), nullable=True),
        sa.ForeignKeyConstraint(["pipeline_id"], ["pipeline_definitions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_pipeline_stages_id"), "pipeline_stages", ["id"], unique=False
    )
    op.create_index(
        op.f("ix_pipeline_stages_pipeline_id"),
        "pipeline_stages",
        ["pipeline_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_pipeline_stages_pipeline_id"), table_name="pipeline_stages"
    )
    op.drop_index(op.f("ix_pipeline_stages_id"), table_name="pipeline_stages")
    op.drop_table("pipeline_stages")
    op.drop_table("pipeline_definitions")
