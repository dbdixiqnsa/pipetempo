"""Keep scheduled script occurrences and the next unrecorded fire time."""

from alembic import op
import sqlalchemy as sa

revision = "f1e3b5c7d9a0"
down_revision = "e6d8f0a2b4c6"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pipeline_runs", sa.Column("scheduled_for", sa.DateTime()))
    op.create_index("ix_pipeline_runs_dispatch", "pipeline_runs", ["status", "scheduled_for", "id"])
    op.create_table(
        "script_schedule_cursors",
        sa.Column("pipeline_id", sa.String(), primary_key=True),
        sa.Column("trigger_id", sa.String(), primary_key=True),
        sa.Column("schedule", sa.String(), nullable=False),
        sa.Column("next_fire_time", sa.DateTime()),
    )


def downgrade():
    op.drop_table("script_schedule_cursors")
    op.drop_index("ix_pipeline_runs_dispatch", table_name="pipeline_runs")
    op.drop_column("pipeline_runs", "scheduled_for")
