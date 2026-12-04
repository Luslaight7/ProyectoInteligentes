"""Historial auditable de recomendaciones y vínculos a partidas externas."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016_replenishment_tracking"
down_revision = "0015_forecast_publications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "replenishment_cases",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("horizon", sa.Integer(), nullable=False),
        sa.UniqueConstraint("material_id", "horizon", name="uq_replenishment_cases_material_horizon"),
        sa.CheckConstraint("horizon BETWEEN 1 AND 90", name="horizon_valid"),
    )
    op.create_index("ix_replenishment_cases_material_id", "replenishment_cases", ["material_id"])
    op.create_table(
        "replenishment_case_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("case_id", sa.Uuid(), sa.ForeignKey("replenishment_cases.id"), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("request", JSONB(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.CheckConstraint("action IN ('revision','link','postpone','discard','resume')", name="action_valid"),
    )
    op.create_index("ix_replenishment_case_events_case_id", "replenishment_case_events", ["case_id"])
    op.create_table(
        "replenishment_order_links",
        sa.Column("line_id", sa.Uuid(), sa.ForeignKey("purchase_order_lines.id"), primary_key=True),
        sa.Column("case_id", sa.Uuid(), sa.ForeignKey("replenishment_cases.id"), nullable=False),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("replenishment_case_events.id"), nullable=False, unique=True),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3",
                           name="quantity_valid"),
    )
    op.create_index("ix_replenishment_order_links_case_id", "replenishment_order_links", ["case_id"])
    for table in ("replenishment_case_events", "replenishment_order_links", "replenishment_cases"):
        op.execute(f"""
            CREATE TRIGGER preserve_{table} BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
            CREATE TRIGGER truncate_{table} BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
        """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM replenishment_cases)")):
        raise RuntimeError("No degradar un esquema con recomendaciones registradas")
    op.drop_table("replenishment_order_links")
    op.drop_table("replenishment_case_events")
    op.drop_table("replenishment_cases")
