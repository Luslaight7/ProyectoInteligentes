"""Planes con referencia a su versión de BOM y registro de reintentos."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_production_plans"
down_revision = "0010_products_bom"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint("uq_bom_versions_product_and_id", "bom_versions", ["product_id", "id"])
    op.create_table(
        "production_plans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("finished_products.id"), nullable=False),
        sa.Column("bom_version_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("planned_on", sa.Date(), nullable=False),
        sa.Column("status", sa.Enum("Planificado", "En proceso", "Completado", "Cancelado",
                                   native_enum=False, create_constraint=True, name="plan_status"),
                  nullable=False, server_default="Planificado"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["product_id", "bom_version_id"], ["bom_versions.product_id", "bom_versions.id"]),
        sa.CheckConstraint("quantity BETWEEN 1 AND 2147483647", name="quantity_valid"),
    )
    op.create_index("ix_production_plans_product_id", "production_plans", ["product_id"])
    op.create_table(
        "production_plan_operations",
        sa.Column("key", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation", sa.String(60), nullable=False),
        sa.Column("request", JSONB(), nullable=False),
        sa.Column("result", JSONB(), nullable=False),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM production_plans)")):
        raise RuntimeError("No degradar un esquema con planes de producción")
    op.drop_table("production_plan_operations")
    op.drop_table("production_plans")
    op.drop_constraint("uq_bom_versions_product_and_id", "bom_versions", type_="unique")
