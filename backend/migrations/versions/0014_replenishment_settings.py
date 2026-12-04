"""Añade configuración de abastecimiento por material."""

import sqlalchemy as sa
from alembic import op

revision = "0014_replenishment_settings"
down_revision = "0013_plan_change_requests"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "material_replenishment_settings",
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), primary_key=True),
        sa.Column("coverage_days", sa.Integer()),
        sa.Column("manual_lead_days", sa.Integer()),
        sa.Column("minimum_stock", sa.Numeric()),
        sa.Column("z", sa.Numeric()),
        sa.CheckConstraint("coverage_days BETWEEN 0 AND 3650", name="coverage_valid"),
        sa.CheckConstraint("manual_lead_days BETWEEN 0 AND 3650", name="lead_valid"),
        sa.CheckConstraint("minimum_stock BETWEEN 0 AND 999999999999.999 AND scale(minimum_stock) <= 3",
                           name="minimum_valid"),
        sa.CheckConstraint("z > 0 AND z <= 99.999 AND scale(z) <= 3", name="z_valid"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM material_replenishment_settings)")):
        raise RuntimeError("No degradar un esquema con configuraciones de abastecimiento")
    op.drop_table("material_replenishment_settings")
