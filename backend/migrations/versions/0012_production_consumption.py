"""Vincular cada salida de fabricación a su plan en el libro de inventario."""

from alembic import op
import sqlalchemy as sa

revision = "0012_production_consumption"
down_revision = "0011_production_plans"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("stock_movements", sa.Column("production_plan_id", sa.Uuid()))
    op.create_foreign_key(None, "stock_movements", "production_plans", ["production_plan_id"], ["id"])
    op.create_index("ix_stock_movements_production_plan_id", "stock_movements", ["production_plan_id"])
    op.execute("""
        CREATE FUNCTION guard_production_consumption() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE plan production_plans%ROWTYPE;
        BEGIN
            IF NEW.production_plan_id IS NULL THEN
                RETURN NEW;
            END IF;
            SELECT * INTO plan FROM production_plans WHERE id = NEW.production_plan_id FOR UPDATE;
            IF NOT FOUND OR plan.status NOT IN ('Planificado', 'En proceso')
                OR NEW.kind <> 'salida'
                OR NOT EXISTS (
                    SELECT 1 FROM bom_lines WHERE bom_version_id = plan.bom_version_id
                        AND material_id = NEW.material_id AND unit = NEW.unit
                )
            THEN
                RAISE EXCEPTION 'Salida incompatible con el plan de producción' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER a_guard_production_consumption BEFORE INSERT ON stock_movements
            FOR EACH ROW EXECUTE FUNCTION guard_production_consumption();
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM stock_movements WHERE production_plan_id IS NOT NULL)")):
        raise RuntimeError("No degradar un esquema con salidas vinculadas a planes de producción")
    op.execute("DROP TRIGGER a_guard_production_consumption ON stock_movements")
    op.execute("DROP FUNCTION guard_production_consumption()")
    op.drop_index("ix_stock_movements_production_plan_id", table_name="stock_movements")
    op.drop_constraint(op.f("fk_stock_movements_production_plan_id_production_plans"),
                       "stock_movements", type_="foreignkey")
    op.drop_column("stock_movements", "production_plan_id")
