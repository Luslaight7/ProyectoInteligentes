"""Pedidos externos, partidas, recepciones atómicas y eventos inmutables."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_purchasing"
down_revision = "0004_inventory"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("suppliers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("code"),
        sa.CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9_-]{0,39}$'", name="code_format"),
        sa.CheckConstraint("name = btrim(name) AND name ~ '[^[:space:]]'", name="name_format"))
    op.create_table("purchase_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("external_reference", sa.String(100), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), sa.ForeignKey("suppliers.id"), nullable=False),
        sa.Column("supplier_name", sa.String(120), nullable=False),
        sa.Column("ordered_on", sa.Date(), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("external_reference"),
        sa.CheckConstraint("external_reference = btrim(external_reference) AND external_reference ~ '[^[:space:]]'", name="reference_valid"))
    op.create_table("purchase_order_lines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("purchase_orders.id"), nullable=False),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("ordered_quantity", sa.Numeric(), nullable=False),
        sa.Column("received_quantity", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("cancelled_quantity", sa.Numeric(), nullable=False, server_default="0"),
        sa.Column("expected_on", sa.Date(), nullable=True),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("unit IN ('pza', 'kg', 'm')", name="unit_valid"),
        sa.CheckConstraint("ordered_quantity > 0 AND ordered_quantity <= 999999999999.999 AND scale(ordered_quantity) <= 3", name="ordered_valid"),
        sa.CheckConstraint("received_quantity >= 0 AND cancelled_quantity >= 0 AND received_quantity + cancelled_quantity <= ordered_quantity AND scale(received_quantity) <= 3 AND scale(cancelled_quantity) <= 3", name="balances_valid"),
        sa.CheckConstraint("unit <> 'pza' OR (ordered_quantity = trunc(ordered_quantity) AND received_quantity = trunc(received_quantity) AND cancelled_quantity = trunc(cancelled_quantity))", name="whole_pieces"))
    op.create_index("ix_purchase_order_lines_order_id", "purchase_order_lines", ["order_id"])
    op.create_table("goods_receipts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("line_id", sa.Uuid(), sa.ForeignKey("purchase_order_lines.id"), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("movement_id", sa.Uuid(), sa.ForeignKey("stock_movements.id"), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.UniqueConstraint("idempotency_key"), sa.UniqueConstraint("movement_id"),
        sa.CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        sa.CheckConstraint("unit IN ('pza', 'kg', 'm') AND (unit <> 'pza' OR quantity = trunc(quantity))", name="unit_valid"),
        sa.CheckConstraint("reference = btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        sa.CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"))
    op.create_index("ix_goods_receipts_line_id", "goods_receipts", ["line_id"])
    op.create_table("purchase_events",
        sa.Column("idempotency_key", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation", sa.String(60), nullable=False),
        sa.Column("entity_id", sa.Uuid(), nullable=False),
        sa.Column("request", JSONB(), nullable=False),
        sa.Column("before", JSONB(), nullable=True),
        sa.Column("after", JSONB(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()))
    op.execute("""
        CREATE FUNCTION guard_purchase_order() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.ordered_on > (CURRENT_TIMESTAMP AT TIME ZONE 'America/Mexico_City')::date THEN
                    RAISE EXCEPTION 'Fecha de pedido futura' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.id, NEW.external_reference, NEW.supplier_id, NEW.supplier_name, NEW.ordered_on, NEW.created_by, NEW.created_at)
                IS DISTINCT FROM (OLD.id, OLD.external_reference, OLD.supplier_id, OLD.supplier_name, OLD.ordered_on, OLD.created_by, OLD.created_at)
                OR OLD.activated_at IS NOT NULL OR NEW.activated_at IS NULL
                OR NOT EXISTS (SELECT 1 FROM purchase_order_lines WHERE order_id = OLD.id
                    AND ordered_quantity > received_quantity + cancelled_quantity) THEN
                RAISE EXCEPTION 'Cabecera o transicion de pedido no editable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER guard_purchase_order BEFORE INSERT OR UPDATE ON purchase_orders
            FOR EACH ROW EXECUTE FUNCTION guard_purchase_order();

        CREATE FUNCTION guard_purchase_line() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE order_date date; activation timestamptz; base_unit text; active_material boolean;
        BEGIN
            SELECT ordered_on, activated_at INTO order_date, activation FROM purchase_orders WHERE id = NEW.order_id FOR UPDATE;
            IF NOT FOUND OR (NEW.expected_on IS NOT NULL AND NEW.expected_on < order_date) THEN
                RAISE EXCEPTION 'Pedido o fecha prevista invalida' USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'INSERT' THEN
                SELECT unit, is_active INTO base_unit, active_material FROM materials WHERE id = NEW.material_id FOR SHARE;
                IF NOT FOUND OR NOT active_material OR NEW.unit IS DISTINCT FROM base_unit OR activation IS NOT NULL
                    OR NEW.received_quantity <> 0 OR NEW.cancelled_quantity <> 0 OR NEW.last_received_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Partida inicial invalida' USING ERRCODE = '23514';
                END IF;
            ELSE
                IF (NEW.id, NEW.order_id, NEW.material_id, NEW.unit) IS DISTINCT FROM (OLD.id, OLD.order_id, OLD.material_id, OLD.unit)
                    OR OLD.ordered_quantity <= OLD.received_quantity + OLD.cancelled_quantity
                    OR NEW.cancelled_quantity < OLD.cancelled_quantity THEN
                    RAISE EXCEPTION 'Partida cerrada o cambio no permitido' USING ERRCODE = '23514';
                END IF;
                IF (NEW.received_quantity, NEW.last_received_at) IS DISTINCT FROM (OLD.received_quantity, OLD.last_received_at)
                    AND pg_trigger_depth() < 2 THEN
                    RAISE EXCEPTION 'Lo recibido solo cambia mediante una recepcion' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER guard_purchase_line BEFORE INSERT OR UPDATE ON purchase_order_lines
            FOR EACH ROW EXECUTE FUNCTION guard_purchase_line();

        CREATE FUNCTION apply_goods_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE order_identifier uuid; activation timestamptz; line purchase_order_lines%ROWTYPE;
                actor_role text; actor_active boolean;
        BEGIN
            SELECT role, is_active INTO actor_role, actor_active FROM users WHERE id = NEW.actor_id FOR SHARE;
            IF NOT FOUND OR NOT actor_active OR actor_role NOT IN ('ADM', 'ALM') THEN
                RAISE EXCEPTION 'Actor sin permiso de recepcion' USING ERRCODE = '23514';
            END IF;
            SELECT order_id INTO order_identifier FROM purchase_order_lines WHERE id = NEW.line_id;
            SELECT activated_at INTO activation FROM purchase_orders WHERE id = order_identifier FOR UPDATE;
            IF NOT FOUND OR activation IS NULL THEN
                RAISE EXCEPTION 'Pedido no pendiente de recepcion' USING ERRCODE = '23514';
            END IF;
            SELECT * INTO line FROM purchase_order_lines WHERE id = NEW.line_id FOR UPDATE;
            IF NEW.unit IS DISTINCT FROM line.unit OR NEW.quantity IS NULL
                OR NOT (NEW.quantity > 0 AND NEW.quantity <= line.ordered_quantity - line.received_quantity - line.cancelled_quantity)
                OR scale(NEW.quantity) > 3 OR (line.unit = 'pza' AND NEW.quantity <> trunc(NEW.quantity)) THEN
                RAISE EXCEPTION 'Recepcion fuera del saldo pendiente o unidad invalida' USING ERRCODE = '23514';
            END IF;
            NEW.movement_id := NEW.id;
            INSERT INTO stock_movements (id, material_id, kind, quantity, unit, reference, reason, actor_id, idempotency_key)
                VALUES (NEW.movement_id, line.material_id, 'entrada', NEW.quantity, NEW.unit,
                    NEW.reference, NEW.reason, NEW.actor_id, NEW.idempotency_key);
            SELECT occurred_at INTO NEW.received_at FROM stock_movements WHERE id = NEW.movement_id;
            UPDATE purchase_order_lines SET received_quantity = received_quantity + NEW.quantity,
                last_received_at = NEW.received_at WHERE id = NEW.line_id;
            RETURN NEW;
        END $$;
        CREATE TRIGGER apply_goods_receipt BEFORE INSERT ON goods_receipts
            FOR EACH ROW EXECUTE FUNCTION apply_goods_receipt();
    """)
    for table in ("goods_receipts", "purchase_events"):
        op.execute(f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement()")
        op.execute(f"CREATE TRIGGER immutable_{table}_truncate BEFORE TRUNCATE ON {table} FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement()")
    for table in ("purchase_orders", "purchase_order_lines"):
        op.execute(f"CREATE TRIGGER preserve_{table} BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement()")
        op.execute(f"CREATE TRIGGER preserve_{table}_truncate BEFORE TRUNCATE ON {table} FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement()")


def downgrade():
    for table in ("purchase_events", "goods_receipts", "purchase_order_lines", "purchase_orders", "suppliers"):
        op.drop_table(table)
    for function in ("apply_goods_receipt", "guard_purchase_line", "guard_purchase_order"):
        op.execute(f"DROP FUNCTION {function}()")
