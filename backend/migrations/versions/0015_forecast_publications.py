"""Pronósticos publicados con alcance operativo o de simulación."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015_forecast_publications"
down_revision = "0014_replenishment_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "replenishment_forecast_publications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("finished_products.id")),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id")),
        sa.Column("source", sa.String(11), nullable=False),
        sa.Column("cutoff_on", sa.Date(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("published_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.CheckConstraint("source IN ('operational','simulation')", name="source_valid"),
        sa.CheckConstraint("(product_id IS NOT NULL) <> (material_id IS NOT NULL)", name="exactly_one_series"),
    )
    op.create_index("ix_replenishment_forecast_scope", "replenishment_forecast_publications", ["source", "cutoff_on"])
    op.execute("""
        CREATE TRIGGER preserve_forecast_publication
            BEFORE UPDATE OR DELETE ON replenishment_forecast_publications
            FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
        CREATE TRIGGER preserve_forecast_publication_truncate
            BEFORE TRUNCATE ON replenishment_forecast_publications
            FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM replenishment_forecast_publications)")):
        raise RuntimeError("No degradar un esquema con pronósticos publicados")
    op.drop_table("replenishment_forecast_publications")
