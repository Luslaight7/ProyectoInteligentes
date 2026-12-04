"""Calendario idempotente, reportes agrupados y solicitudes de reevaluación."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0019_notification_schedule"
down_revision = "0018_risk_incidents"
branch_labels = None
depends_on = None

SOURCE_TABLES = (
    "materials", "finished_products", "bom_versions", "production_plans", "stock_movements",
    "purchase_orders", "purchase_order_lines", "replacement_agreements",
    "material_replenishment_settings", "replenishment_material_history",
)


def upgrade():
    op.create_table("notification_recheck_requests",
                    sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True))
    op.create_table(
        "notification_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("local_day", sa.Date(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.UniqueConstraint("kind", "local_day", name="uq_notification_runs_kind_day"),
        sa.CheckConstraint("kind IN ('evaluation','report')", name="kind_valid"),
    )
    op.create_table(
        "notification_report_deliveries",
        sa.Column("run_id", sa.Uuid(), sa.ForeignKey("notification_runs.id"), primary_key=True),
        sa.Column("recipient_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
    )
    op.create_index("ix_notification_report_deliveries_recipient_id", "notification_report_deliveries", ["recipient_id"])
    op.execute("""
        CREATE FUNCTION request_notification_recheck() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO notification_recheck_requests DEFAULT VALUES;
            RETURN NULL;
        END;
        $$;
    """)
    for table in SOURCE_TABLES:
        op.execute(f"""
            CREATE TRIGGER request_notification_recheck AFTER INSERT OR UPDATE OR DELETE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION request_notification_recheck();
        """)
    op.execute("""
        CREATE TRIGGER request_notification_recheck AFTER INSERT ON replenishment_forecast_publications
            FOR EACH ROW WHEN (NEW.source = 'operational')
            EXECUTE FUNCTION request_notification_recheck();
    """)
    for table in ("notification_runs", "notification_report_deliveries"):
        op.execute(f"""
            CREATE TRIGGER preserve_{table} BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
            CREATE TRIGGER truncate_{table} BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
        """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM notification_runs)")):
        raise RuntimeError("No degradar un esquema con ejecuciones de notificaciones registradas")
    for table in (*SOURCE_TABLES, "replenishment_forecast_publications"):
        op.execute(f"DROP TRIGGER request_notification_recheck ON {table}")
    op.execute("DROP FUNCTION request_notification_recheck()")
    op.drop_table("notification_report_deliveries")
    op.drop_table("notification_runs")
    op.drop_table("notification_recheck_requests")
