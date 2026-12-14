"""Distinguish one-shot scripts from foreground services."""

import sqlalchemy as sa
from alembic import op

revision = "d4c6e8f0a2b4"
down_revision = "b2a4c6d8e0f1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "pipeline_definitions",
        sa.Column("pipeline_type", sa.String(), nullable=False, server_default="script"),
    )
    # SQLite INTEGER already stores 64-bit values. Avoid copying the run history.
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("pipeline_runs", "duration", existing_type=sa.Integer(), type_=sa.BigInteger())


def downgrade():
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("pipeline_runs", "duration", existing_type=sa.BigInteger(), type_=sa.Integer())
    with op.batch_alter_table("pipeline_definitions") as table:
        table.drop_column("pipeline_type")
