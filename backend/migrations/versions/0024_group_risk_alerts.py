"""Agrupa faltantes por evaluación y conserva los enlaces individuales."""

import sqlalchemy as sa
from alembic import op

revision = "0024_group_risk_alerts"
down_revision = "0023_remove_scenario_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "risk_alert_group_members",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["risk_incident_events.id"]),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index("ix_risk_alert_group_members_group_id", "risk_alert_group_members", ["group_id"])
    # Conservar las entregas ya preparadas y agrupar las evaluaciones restantes.
    op.execute("""
        WITH groups AS (
            SELECT e.evaluated_at, min(e.id::text)::uuid AS group_id
            FROM risk_incident_events e
            LEFT JOIN notification_android_deliveries d ON d.risk_event_id = e.id
            WHERE e.action IN ('open','escalate')
            GROUP BY e.evaluated_at
            HAVING count(DISTINCT e.id) > 1 AND count(d.id) = 0
        )
        INSERT INTO risk_alert_group_members (event_id, group_id)
        SELECT e.id, groups.group_id FROM risk_incident_events e
        JOIN groups ON e.evaluated_at = groups.evaluated_at
        WHERE e.action IN ('open','escalate')
    """)


def downgrade():
    op.drop_index("ix_risk_alert_group_members_group_id", table_name="risk_alert_group_members")
    op.drop_table("risk_alert_group_members")
