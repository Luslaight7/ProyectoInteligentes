"""Catálogo de materiales, sin modificar usuarios ni generar existencias."""

from alembic import op
import sqlalchemy as sa

revision = "0003_materials"
down_revision = "0002_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("materials",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sku", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("unit", sa.Enum("pza", "kg", "m", native_enum=False,
                                  create_constraint=True, name="material_unit"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("sku"),
        sa.CheckConstraint("sku ~ '^[A-Z0-9][A-Z0-9_-]{0,39}$'", name="sku_format"),
        sa.CheckConstraint("name = btrim(name) AND name ~ '[^[:space:]]'", name="name_format"),
    )


def downgrade():
    op.drop_table("materials")
