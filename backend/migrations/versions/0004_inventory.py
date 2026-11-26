"""Existencias y movimientos inmutables; guarda cantidades exactas sin redondeo."""

from alembic import op
import sqlalchemy as sa

revision = "0004_inventory"
down_revision = "0003_materials"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("stock_balances",
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), primary_key=True),
        sa.Column("quantity", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity >= 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        sa.CheckConstraint("version >= 0", name="version_valid"),
    )
    op.create_table("stock_movements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("kind", sa.Enum("entrada", "salida", native_enum=False, create_constraint=True, name="movement_kind"), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.Column("unit", sa.Enum("pza", "kg", "m", native_enum=False, create_constraint=True, name="movement_unit"), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("balance_before", sa.Numeric(), nullable=False),
        sa.Column("balance_after", sa.Numeric(), nullable=False),
        sa.Column("stock_version", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("material_id", "stock_version", name="uq_stock_movements_material_version"),
        sa.CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        sa.CheckConstraint("unit <> 'pza' OR quantity = trunc(quantity)", name="whole_pieces"),
        sa.CheckConstraint("balance_before >= 0 AND balance_after >= 0 AND balance_after <= 999999999999.999", name="balances_valid"),
        sa.CheckConstraint("(kind = 'entrada' AND balance_after = balance_before + quantity) OR (kind = 'salida' AND balance_after = balance_before - quantity)", name="balance_equation"),
        sa.CheckConstraint("stock_version > 0", name="version_valid"),
        sa.CheckConstraint("reference = btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        sa.CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
    )
    op.create_index("ix_stock_movements_material_id", "stock_movements", ["material_id"])
    # F2-01 no tenía existencias ni movimientos. Cero es el saldo registrado inicial,
    # no una afirmación de haber contado físicamente el almacén.
    op.execute("INSERT INTO stock_balances (material_id) SELECT id FROM materials")
    op.execute("""
        CREATE FUNCTION initialize_material_balance() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO stock_balances (material_id) VALUES (NEW.id);
            RETURN NEW;
        END $$;
        CREATE TRIGGER initialize_material_balance AFTER INSERT ON materials
            FOR EACH ROW EXECUTE FUNCTION initialize_material_balance();

        CREATE FUNCTION guard_stock_balance() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') OR pg_trigger_depth() < 2 THEN
                RAISE EXCEPTION 'El saldo solo cambia mediante movimientos' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER guard_stock_balance BEFORE INSERT OR UPDATE OR DELETE ON stock_balances
            FOR EACH ROW EXECUTE FUNCTION guard_stock_balance();
        CREATE TRIGGER guard_stock_balance_truncate BEFORE TRUNCATE ON stock_balances
            FOR EACH STATEMENT EXECUTE FUNCTION guard_stock_balance();

        CREATE FUNCTION immutable_stock_movement() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'El movimiento es inmutable; requiere compensacion autorizada' USING ERRCODE = '23514';
        END $$;
        CREATE TRIGGER immutable_stock_movement BEFORE UPDATE OR DELETE ON stock_movements
            FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
        CREATE TRIGGER immutable_stock_movement_truncate BEFORE TRUNCATE ON stock_movements
            FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();

        CREATE FUNCTION protect_material_unit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.unit IS DISTINCT FROM OLD.unit AND EXISTS (
                SELECT 1 FROM stock_movements WHERE material_id = OLD.id
            ) THEN
                RAISE EXCEPTION 'No cambiar unidad de un material con movimientos' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER protect_material_unit BEFORE UPDATE OF unit ON materials
            FOR EACH ROW EXECUTE FUNCTION protect_material_unit();

        CREATE FUNCTION apply_stock_movement() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            writer_role text;
            writer_active boolean;
            base_unit text;
            material_active boolean;
            previous_quantity numeric;
            previous_version bigint;
            next_quantity numeric;
        BEGIN
            SELECT role, is_active INTO writer_role, writer_active FROM users
                WHERE id = NEW.actor_id FOR SHARE;
            IF NOT FOUND OR NOT writer_active OR writer_role NOT IN ('ADM', 'ALM') THEN
                RAISE EXCEPTION 'Actor sin permiso para mover existencias' USING ERRCODE = '23514';
            END IF;
            SELECT unit, is_active INTO base_unit, material_active FROM materials
                WHERE id = NEW.material_id FOR UPDATE;
            IF NOT FOUND OR NOT material_active OR NEW.unit IS DISTINCT FROM base_unit THEN
                RAISE EXCEPTION 'Material inexistente, inactivo o unidad incompatible' USING ERRCODE = '23514';
            END IF;
            IF NEW.quantity IS NULL OR NOT (NEW.quantity > 0 AND NEW.quantity <= 999999999999.999
                AND scale(NEW.quantity) <= 3) OR
                (base_unit = 'pza' AND NEW.quantity <> trunc(NEW.quantity)) THEN
                RAISE EXCEPTION 'Cantidad invalida; no se permite redondeo' USING ERRCODE = '23514';
            END IF;
            IF NEW.kind IS NULL OR NEW.kind NOT IN ('entrada', 'salida') THEN
                RAISE EXCEPTION 'Tipo de movimiento no permitido' USING ERRCODE = '23514';
            END IF;
            SELECT quantity, version INTO previous_quantity, previous_version FROM stock_balances
                WHERE material_id = NEW.material_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Falta registro de existencias' USING ERRCODE = '23514';
            END IF;
            next_quantity := previous_quantity + CASE WHEN NEW.kind = 'entrada'
                THEN NEW.quantity ELSE -NEW.quantity END;
            IF next_quantity < 0 OR next_quantity > 999999999999.999 THEN
                RAISE EXCEPTION 'Saldo fuera de rango; movimiento rechazado' USING ERRCODE = '23514';
            END IF;
            NEW.balance_before := previous_quantity;
            NEW.balance_after := next_quantity;
            NEW.stock_version := previous_version + 1;
            NEW.occurred_at := clock_timestamp();
            UPDATE stock_balances SET quantity = next_quantity, version = NEW.stock_version,
                updated_at = NEW.occurred_at WHERE material_id = NEW.material_id;
            RETURN NEW;
        END $$;
        CREATE TRIGGER apply_stock_movement BEFORE INSERT ON stock_movements
            FOR EACH ROW EXECUTE FUNCTION apply_stock_movement();
    """)


def downgrade():
    # Solo ejecutar en esquemas temporales de prueba o con aprobación explícita.
    op.execute("DROP TRIGGER protect_material_unit ON materials")
    op.execute("DROP TRIGGER initialize_material_balance ON materials")
    op.drop_table("stock_movements")
    op.drop_table("stock_balances")
    for function in ("apply_stock_movement", "protect_material_unit", "immutable_stock_movement",
                     "guard_stock_balance", "initialize_material_balance"):
        op.execute(f"DROP FUNCTION {function}()")
