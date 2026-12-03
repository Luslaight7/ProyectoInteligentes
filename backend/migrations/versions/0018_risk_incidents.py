"""Un incidente activo por material y un aviso por evento y destinatario."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0018_risk_incidents"
down_revision = "0017_material_history"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "risk_incidents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("closed_at >= opened_at", name="chronology"),
    )
    op.create_index("ix_risk_incidents_material_id", "risk_incidents", ["material_id"])
    op.create_index("uq_risk_incidents_active_material", "risk_incidents", ["material_id"], unique=True,
                    postgresql_where=sa.text("closed_at IS NULL"))
    op.create_table(
        "risk_incident_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("incident_id", sa.Uuid(), sa.ForeignKey("risk_incidents.id"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_shortage", sa.Date()),
        sa.Column("shortage_quantity", sa.Numeric()),
        sa.Column("reasons", JSONB(), nullable=False),
        sa.UniqueConstraint("incident_id", "sequence", name="uq_risk_incident_event_sequence"),
        sa.CheckConstraint("sequence > 0", name="sequence_positive"),
        sa.CheckConstraint(
            "(action = 'close' AND first_shortage IS NULL AND shortage_quantity IS NULL) OR "
            "(action IN ('open','escalate') AND first_shortage IS NOT NULL "
            "AND shortage_quantity IS NOT NULL AND shortage_quantity > 0)", name="event_risk"),
    )
    op.create_table(
        "risk_alert_deliveries",
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("risk_incident_events.id"), primary_key=True),
        sa.Column("recipient_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
    )
    op.create_index("ix_risk_alert_deliveries_recipient_id", "risk_alert_deliveries", ["recipient_id"])
    for table in ("risk_incident_events", "risk_alert_deliveries"):
        op.execute(f"""
            CREATE TRIGGER preserve_{table} BEFORE UPDATE OR DELETE ON {table}
                FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
            CREATE TRIGGER truncate_{table} BEFORE TRUNCATE ON {table}
                FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
        """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM risk_incidents)")):
        raise RuntimeError("No degradar un esquema con incidentes registrados")
    op.drop_table("risk_alert_deliveries")
    op.drop_table("risk_incident_events")
    op.drop_table("risk_incidents")
