"""Guarda cortes del escenario fuera de los reportes operativos."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022_scenario_reports"
down_revision = "0021_android_target"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "replenishment_scenario_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("local_day", sa.Date(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("captured_by", sa.Uuid(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(["captured_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_replenishment_scenario_reports_captured_at",
                    "replenishment_scenario_reports", ["captured_at"])


def downgrade():
    op.drop_index("ix_replenishment_scenario_reports_captured_at", table_name="replenishment_scenario_reports")
    op.drop_table("replenishment_scenario_reports")
