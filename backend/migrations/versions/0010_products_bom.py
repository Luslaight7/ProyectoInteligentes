"""Productos terminados y BOM de un nivel, versionadas e inmutables."""

from alembic import op
import sqlalchemy as sa

revision = "0010_products_bom"
down_revision = "0009_returns_replacements"
branch_labels = None
depends_on = None


IMMUTABILITY = """
CREATE FUNCTION guard_bom_version_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF ROW(NEW.id,NEW.product_id,NEW.version_number,NEW.created_by,NEW.created_at)
    IS DISTINCT FROM ROW(OLD.id,OLD.product_id,OLD.version_number,OLD.created_by,OLD.created_at)
 THEN RAISE EXCEPTION 'Identidad de BOM inmutable' USING ERRCODE='23514'; END IF;
 IF OLD.sealed_at IS NOT NULL AND NEW.sealed_at IS DISTINCT FROM OLD.sealed_at
 THEN RAISE EXCEPTION 'Sello de BOM inmutable' USING ERRCODE='23514'; END IF;
 IF NEW.is_active AND NEW.sealed_at IS NULL
 THEN RAISE EXCEPTION 'BOM no sellada' USING ERRCODE='23514'; END IF;
 IF NEW.is_active AND (NEW.activated_by IS NULL OR NEW.activated_at IS NULL)
 THEN RAISE EXCEPTION 'Activacion incompleta' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE FUNCTION guard_bom_line_change() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE sealed timestamptz;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Linea de BOM inmutable' USING ERRCODE='23514'; END IF;
 SELECT sealed_at INTO sealed FROM bom_versions WHERE id=NEW.bom_version_id FOR UPDATE;
 IF sealed IS NOT NULL THEN RAISE EXCEPTION 'BOM sellada' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_bom_version_update BEFORE UPDATE ON bom_versions FOR EACH ROW EXECUTE FUNCTION guard_bom_version_update();
CREATE TRIGGER guard_bom_version_delete BEFORE DELETE ON bom_versions FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER guard_bom_line_change BEFORE INSERT OR UPDATE OR DELETE ON bom_lines FOR EACH ROW EXECUTE FUNCTION guard_bom_line_change();
"""


def upgrade():
    op.create_table("finished_products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sku", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("sku"),
        sa.CheckConstraint("sku ~ '^[A-Z0-9][A-Z0-9_-]{0,39}$'", name="sku_format"),
        sa.CheckConstraint("name = btrim(name) AND name ~ '[^[:space:]]'", name="name_format"))
    op.create_table("bom_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("finished_products.id"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("sealed_at", sa.DateTime(timezone=True)),
        sa.Column("activated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("product_id", "version_number"),
        sa.CheckConstraint("version_number > 0", name="version_positive"))
    op.create_index("ix_bom_versions_product_id", "bom_versions", ["product_id"])
    op.create_index("uq_bom_versions_active_product", "bom_versions", ["product_id"], unique=True,
                    postgresql_where=sa.text("is_active"))
    op.create_table("bom_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("bom_version_id", sa.Uuid(), sa.ForeignKey("bom_versions.id"), nullable=False),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.Column("unit", sa.Enum("pza", "kg", "m", native_enum=False,
                                  create_constraint=True, name="bom_line_unit"), nullable=False),
        sa.UniqueConstraint("bom_version_id", "material_id"),
        sa.CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        sa.CheckConstraint("unit <> 'pza' OR quantity = trunc(quantity)", name="whole_pieces"))
    op.create_index("ix_bom_lines_bom_version_id", "bom_lines", ["bom_version_id"])
    op.create_index("ix_bom_lines_material_id", "bom_lines", ["material_id"])
    op.execute(IMMUTABILITY)


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM bom_versions")):
        raise RuntimeError("No degradar un esquema con versiones de BOM")
    op.execute("DROP TRIGGER guard_bom_line_change ON bom_lines")
    op.execute("DROP TRIGGER guard_bom_version_delete ON bom_versions")
    op.execute("DROP TRIGGER guard_bom_version_update ON bom_versions")
    op.execute("DROP FUNCTION guard_bom_line_change()")
    op.execute("DROP FUNCTION guard_bom_version_update()")
    op.drop_table("bom_lines")
    op.drop_table("bom_versions")
    op.drop_table("finished_products")
