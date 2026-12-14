"""Index the active-run count used by admission and the resource dashboard."""

from alembic import op

revision = "e6d8f0a2b4c6"
down_revision = "d4c6e8f0a2b4"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_pipeline_runs_status", "pipeline_runs", ["status"])


def downgrade():
    op.drop_index("ix_pipeline_runs_status", table_name="pipeline_runs")
