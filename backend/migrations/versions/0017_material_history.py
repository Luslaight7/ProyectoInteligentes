"""Evidencia diaria de consumo y evaluación por mes y material."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017_material_history"
down_revision = "0016_replenishment_tracking"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "replenishment_material_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.CheckConstraint("extract(day from month) = 1", name="month_start"),
    )
    op.create_index("ix_replenishment_history_month_material", "replenishment_material_history", ["month", "material_id"])
    op.execute("""
        CREATE TRIGGER preserve_replenishment_material_history
            BEFORE UPDATE OR DELETE ON replenishment_material_history
            FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
        CREATE TRIGGER truncate_replenishment_material_history
            BEFORE TRUNCATE ON replenishment_material_history
            FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM replenishment_material_history)")):
        raise RuntimeError("No degradar un esquema con historial de materiales publicado")
    op.drop_table("replenishment_material_history")
