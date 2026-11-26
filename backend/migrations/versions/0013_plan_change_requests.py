"""Doble intervención para cambios y cancelaciones de planes en proceso."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013_plan_change_requests"
down_revision = "0012_production_consumption"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("production_plans", sa.Column("revision", sa.BigInteger(), nullable=False, server_default="0"))
    op.create_table(
        "production_plan_change_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("plan_id", sa.Uuid(), sa.ForeignKey("production_plans.id"), nullable=False),
        sa.Column("action", sa.String(6), nullable=False),
        sa.Column("expected_revision", sa.BigInteger(), nullable=False),
        sa.Column("proposed", JSONB(), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("status", sa.String(9), nullable=False, server_default="Pendiente"),
        sa.Column("requester_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("review_reason", sa.String(300)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("action IN ('modify', 'cancel')", name="action_valid"),
        sa.CheckConstraint("reviewer_id IS NULL OR reviewer_id <> requester_id", name="independent_reviewer"),
        sa.CheckConstraint("""(status = 'Pendiente' AND reviewer_id IS NULL AND review_reason IS NULL AND reviewed_at IS NULL)
            OR (status IN ('Aprobada', 'Rechazada') AND reviewer_id IS NOT NULL
                AND review_reason IS NOT NULL AND reviewed_at IS NOT NULL)""", name="review_complete"),
    )
    op.create_index("ix_production_plan_change_requests_plan_id", "production_plan_change_requests", ["plan_id"])
    op.execute("""
        CREATE FUNCTION bump_production_plan_revision() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            NEW.revision := OLD.revision;
            IF ROW(NEW.quantity, NEW.planned_on, NEW.bom_version_id, NEW.status)
                IS DISTINCT FROM ROW(OLD.quantity, OLD.planned_on, OLD.bom_version_id, OLD.status)
            THEN
                NEW.revision := OLD.revision + 1;
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER bump_production_plan_revision BEFORE UPDATE ON production_plans
            FOR EACH ROW EXECUTE FUNCTION bump_production_plan_revision();

        CREATE FUNCTION guard_plan_change_request() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.status = 'Pendiente' AND EXISTS (
                    SELECT 1 FROM users WHERE id = NEW.requester_id AND is_active AND role IN ('ADM', 'PRO')
                ) THEN RETURN NEW; END IF;
            ELSIF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'Pendiente' AND NEW.status IN ('Aprobada', 'Rechazada')
                    AND ROW(NEW.id, NEW.plan_id, NEW.action, NEW.expected_revision, NEW.proposed,
                            NEW.reason, NEW.requester_id, NEW.created_at)
                        IS NOT DISTINCT FROM
                        ROW(OLD.id, OLD.plan_id, OLD.action, OLD.expected_revision, OLD.proposed,
                            OLD.reason, OLD.requester_id, OLD.created_at)
                    AND EXISTS (SELECT 1 FROM users WHERE id = NEW.reviewer_id AND is_active AND role = 'ADM')
                THEN RETURN NEW; END IF;
            END IF;
            RAISE EXCEPTION 'Cambio inválido a solicitud de producción' USING ERRCODE = '23514';
        END $$;
        CREATE TRIGGER guard_plan_change_request BEFORE INSERT OR UPDATE OR DELETE ON production_plan_change_requests
            FOR EACH ROW EXECUTE FUNCTION guard_plan_change_request();
        CREATE TRIGGER preserve_plan_change_requests BEFORE TRUNCATE ON production_plan_change_requests
            FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM production_plan_change_requests)")):
        raise RuntimeError("No degradar un esquema con solicitudes de cambios de producción")
    op.drop_table("production_plan_change_requests")
    op.execute("DROP FUNCTION guard_plan_change_request()")
    op.execute("DROP TRIGGER bump_production_plan_revision ON production_plans")
    op.execute("DROP FUNCTION bump_production_plan_revision()")
    op.drop_column("production_plans", "revision")
