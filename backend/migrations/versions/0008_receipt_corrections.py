"""Correcciones autorizadas de recepciones, con compensación inmutable."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008_receipt_corrections"
down_revision = "0007_order_reopenings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("receipt_corrections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("receipt_id", sa.Uuid(), sa.ForeignKey("goods_receipts.id"), nullable=False),
        sa.Column("reopening_id", sa.Uuid(), sa.ForeignKey("purchase_order_reopenings.id"), unique=True),
        sa.Column("expected_quantity", sa.Numeric(), nullable=False),
        sa.Column("corrected_quantity", sa.Numeric(), nullable=False),
        sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("requester_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="Pendiente"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("review_reason", sa.String(300)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("decision_key", sa.Uuid(), unique=True),
        sa.Column("movement_id", sa.Uuid(), sa.ForeignKey("stock_movements.id"), unique=True),
        sa.CheckConstraint("expected_quantity >= 0 AND corrected_quantity >= 0 AND corrected_quantity <> expected_quantity AND scale(expected_quantity) <= 3 AND scale(corrected_quantity) <= 3", name="quantities_valid"),
        sa.CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR (expected_quantity=trunc(expected_quantity) AND corrected_quantity=trunc(corrected_quantity)))", name="unit_valid"),
        sa.CheckConstraint("status IN ('Pendiente','Aprobada','Rechazada')", name="status_valid"),
        sa.CheckConstraint("reviewer_id IS NULL OR reviewer_id <> requester_id", name="no_self_review"),
        sa.CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"))
    op.create_index("ix_receipt_corrections_receipt_id", "receipt_corrections", ["receipt_id"])
    op.create_index("uq_receipt_corrections_pending", "receipt_corrections", ["receipt_id"], unique=True,
                    postgresql_where=sa.text("status = 'Pendiente'"))
    op.create_table("receipt_correction_operations",
        sa.Column("key", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation", sa.String(30), nullable=False),
        sa.Column("payload", JSONB(), nullable=False), sa.Column("result", JSONB(), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False))
    op.add_column("stock_movements", sa.Column("correction_id", sa.Uuid()))
    op.create_foreign_key(op.f("fk_stock_movements_correction_id_receipt_corrections"), "stock_movements", "receipt_corrections", ["correction_id"], ["id"])
    op.create_unique_constraint(op.f("uq_stock_movements_correction_id"), "stock_movements", ["correction_id"])
    op.drop_constraint(op.f("ck_stock_movements_movement_kind"), "stock_movements", type_="check")
    op.alter_column("stock_movements", "kind", type_=sa.String(18))
    op.create_check_constraint("movement_kind", "stock_movements", "kind IN ('entrada','salida','ajuste_entrada','ajuste_salida','correccion_entrada','correccion_salida')")
    op.drop_constraint(op.f("ck_stock_movements_balance_equation"), "stock_movements", type_="check")
    op.create_check_constraint("balance_equation", "stock_movements", "(kind IN ('entrada','ajuste_entrada','correccion_entrada') AND balance_after=balance_before+quantity) OR (kind IN ('salida','ajuste_salida','correccion_salida') AND balance_after=balance_before-quantity)")
    op.execute(MOVEMENT_FUNCTION)
    op.execute(CORRECTION_FUNCTIONS)


MOVEMENT_FUNCTION = """
CREATE OR REPLACE FUNCTION apply_stock_movement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u users%ROWTYPE; m materials%ROWTYPE; b stock_balances%ROWTYPE;
 a stock_adjustments%ROWTYPE; c receipt_corrections%ROWTYPE; following numeric; correction_material uuid;
BEGIN
 SELECT * INTO u FROM users WHERE id=NEW.actor_id FOR SHARE;
 IF NOT FOUND OR NOT u.is_active OR u.role NOT IN ('ADM','ALM') THEN RAISE EXCEPTION 'Actor sin permiso' USING ERRCODE='23514'; END IF;
 IF NEW.kind IN ('ajuste_entrada','ajuste_salida') THEN
  SELECT * INTO a FROM stock_adjustments WHERE id=NEW.adjustment_id;
  IF pg_trigger_depth()<2 OR a.id IS NULL OR a.status<>'Pendiente' OR u.role<>'ADM' OR NEW.actor_id=a.requester_id
   OR NEW.material_id<>a.material_id OR NEW.quantity<>abs(a.counted_quantity-a.expected_quantity) OR NEW.unit<>a.unit
   OR NEW.kind<>(CASE WHEN a.counted_quantity>a.expected_quantity THEN 'ajuste_entrada' ELSE 'ajuste_salida' END)
   OR NEW.correction_id IS NOT NULL THEN RAISE EXCEPTION 'Ajuste no autorizado' USING ERRCODE='23514'; END IF;
 ELSIF NEW.kind IN ('correccion_entrada','correccion_salida') THEN
  SELECT * INTO c FROM receipt_corrections WHERE id=NEW.correction_id;
  SELECT l.material_id INTO correction_material FROM goods_receipts r JOIN purchase_order_lines l ON l.id=r.line_id WHERE r.id=c.receipt_id;
  IF pg_trigger_depth()<2 OR c.id IS NULL OR c.status<>'Pendiente' OR u.role<>'ADM' OR NEW.actor_id=c.requester_id
   OR NEW.quantity<>abs(c.corrected_quantity-c.expected_quantity) OR NEW.unit<>c.unit OR NEW.material_id<>correction_material OR NEW.adjustment_id IS NOT NULL
   OR NEW.kind<>(CASE WHEN c.corrected_quantity>c.expected_quantity THEN 'correccion_entrada' ELSE 'correccion_salida' END)
   THEN RAISE EXCEPTION 'Correccion no autorizada' USING ERRCODE='23514'; END IF;
 ELSIF NEW.kind NOT IN ('entrada','salida') OR NEW.adjustment_id IS NOT NULL OR NEW.correction_id IS NOT NULL THEN
  RAISE EXCEPTION 'Tipo de movimiento no permitido' USING ERRCODE='23514';
 END IF;
 SELECT * INTO m FROM materials WHERE id=NEW.material_id FOR UPDATE;
 IF NOT FOUND OR NOT m.is_active OR NEW.unit IS DISTINCT FROM m.unit THEN RAISE EXCEPTION 'Material incompatible' USING ERRCODE='23514'; END IF;
 IF NEW.quantity IS NULL OR NEW.quantity<=0 OR NEW.quantity>999999999999.999 OR scale(NEW.quantity)>3 OR (m.unit='pza' AND NEW.quantity<>trunc(NEW.quantity)) THEN RAISE EXCEPTION 'Cantidad invalida' USING ERRCODE='23514'; END IF;
 SELECT * INTO b FROM stock_balances WHERE material_id=NEW.material_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Falta saldo' USING ERRCODE='23514'; END IF;
 IF NEW.adjustment_id IS NOT NULL AND b.version<>a.observed_version THEN RAISE EXCEPTION 'Conteo desactualizado' USING ERRCODE='23514'; END IF;
 following:=b.quantity+CASE WHEN NEW.kind IN ('entrada','ajuste_entrada','correccion_entrada') THEN NEW.quantity ELSE -NEW.quantity END;
 IF following<0 OR following>999999999999.999 THEN RAISE EXCEPTION 'Saldo fuera de rango' USING ERRCODE='23514'; END IF;
 NEW.balance_before:=b.quantity; NEW.balance_after:=following; NEW.stock_version:=b.version+1; NEW.occurred_at:=clock_timestamp();
 UPDATE stock_balances SET quantity=following,version=NEW.stock_version,updated_at=NEW.occurred_at WHERE material_id=NEW.material_id;
 RETURN NEW;
END $$;
"""

CORRECTION_FUNCTIONS = """
CREATE OR REPLACE FUNCTION guard_purchase_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE order_date date; activation timestamptz; base_unit text; active_material boolean;
BEGIN
 SELECT ordered_on,activated_at INTO order_date,activation FROM purchase_orders WHERE id=NEW.order_id FOR UPDATE;
 IF NOT FOUND OR (NEW.expected_on IS NOT NULL AND NEW.expected_on<order_date) THEN RAISE EXCEPTION 'Pedido o fecha prevista invalida' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' THEN
  SELECT unit,is_active INTO base_unit,active_material FROM materials WHERE id=NEW.material_id FOR SHARE;
  IF NOT FOUND OR NOT active_material OR NEW.unit IS DISTINCT FROM base_unit OR activation IS NOT NULL OR NEW.received_quantity<>0 OR NEW.cancelled_quantity<>0 OR NEW.last_received_at IS NOT NULL THEN RAISE EXCEPTION 'Partida inicial invalida' USING ERRCODE='23514'; END IF;
 ELSE
  IF (NEW.id,NEW.order_id,NEW.material_id,NEW.unit) IS DISTINCT FROM (OLD.id,OLD.order_id,OLD.material_id,OLD.unit)
   OR NEW.cancelled_quantity<OLD.cancelled_quantity
   OR (OLD.ordered_quantity<=OLD.received_quantity+OLD.cancelled_quantity AND pg_trigger_depth()<2) THEN
   RAISE EXCEPTION 'Partida cerrada o cambio no permitido' USING ERRCODE='23514'; END IF;
  IF (NEW.received_quantity,NEW.last_received_at) IS DISTINCT FROM (OLD.received_quantity,OLD.last_received_at) AND pg_trigger_depth()<2 THEN RAISE EXCEPTION 'Lo recibido solo cambia mediante recepcion o correccion' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION guard_order_reopening() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE actor_role text; actor_active boolean; activation timestamptz;
BEGIN
 IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND OLD.closed_at IS NULL AND NEW.closed_at IS NOT NULL
  AND ROW(NEW.id,NEW.order_id,NEW.opened_by,NEW.reason,NEW.opened_at) IS NOT DISTINCT FROM ROW(OLD.id,OLD.order_id,OLD.opened_by,OLD.reason,OLD.opened_at) THEN RETURN NEW; END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Reapertura inmutable' USING ERRCODE='23514'; END IF;
 SELECT role,is_active INTO actor_role,actor_active FROM users WHERE id=NEW.opened_by FOR SHARE;
 SELECT activated_at INTO activation FROM purchase_orders WHERE id=NEW.order_id FOR UPDATE;
 IF actor_role<>'ADM' OR NOT actor_active OR activation IS NULL OR EXISTS(SELECT 1 FROM purchase_order_lines WHERE order_id=NEW.order_id AND ordered_quantity>received_quantity+cancelled_quantity)
  OR NOT EXISTS(SELECT 1 FROM goods_receipts r JOIN purchase_order_lines l ON l.id=r.line_id WHERE l.order_id=NEW.order_id) OR NEW.closed_at IS NOT NULL THEN RAISE EXCEPTION 'Reapertura invalida' USING ERRCODE='23514'; END IF;
 NEW.opened_at:=clock_timestamp(); RETURN NEW;
END $$;

CREATE FUNCTION guard_receipt_correction() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r goods_receipts%ROWTYPE; l purchase_order_lines%ROWTYPE; u users%ROWTYPE; current_qty numeric; delta numeric; rid uuid;
BEGIN
 IF TG_OP='INSERT' THEN
  SELECT * INTO u FROM users WHERE id=NEW.requester_id FOR SHARE;
  SELECT * INTO r FROM goods_receipts WHERE id=NEW.receipt_id FOR SHARE;
  SELECT * INTO l FROM purchase_order_lines WHERE id=r.line_id FOR UPDATE;
  SELECT r.quantity+COALESCE((SELECT sum(corrected_quantity-expected_quantity) FROM receipt_corrections WHERE receipt_id=r.id AND status='Aprobada'),0) INTO current_qty;
  IF u.role NOT IN ('ADM','ALM') OR NOT u.is_active OR r.id IS NULL OR NEW.unit<>r.unit OR NEW.expected_quantity<>current_qty OR NEW.corrected_quantity=current_qty
   OR NEW.corrected_quantity<0 OR NEW.corrected_quantity + (l.received_quantity-current_qty) + l.cancelled_quantity > l.ordered_quantity
   OR NEW.status<>'Pendiente' OR NEW.reviewer_id IS NOT NULL OR NEW.movement_id IS NOT NULL THEN RAISE EXCEPTION 'Solicitud de correccion invalida' USING ERRCODE='23514'; END IF;
  IF l.ordered_quantity=l.received_quantity+l.cancelled_quantity THEN
   SELECT id INTO rid FROM purchase_order_reopenings WHERE id=NEW.reopening_id AND order_id=l.order_id AND closed_at IS NULL FOR UPDATE;
   IF rid IS NULL THEN RAISE EXCEPTION 'Pedido cerrado requiere reapertura' USING ERRCODE='23514'; END IF;
  ELSIF NEW.reopening_id IS NOT NULL THEN RAISE EXCEPTION 'Reapertura no corresponde' USING ERRCODE='23514'; END IF;
  NEW.created_at:=clock_timestamp(); RETURN NEW;
 END IF;
 IF ROW(NEW.id,NEW.receipt_id,NEW.reopening_id,NEW.expected_quantity,NEW.corrected_quantity,NEW.unit,
        NEW.requester_id,NEW.reason,NEW.created_at) IS DISTINCT FROM
       ROW(OLD.id,OLD.receipt_id,OLD.reopening_id,OLD.expected_quantity,OLD.corrected_quantity,OLD.unit,
        OLD.requester_id,OLD.reason,OLD.created_at) THEN RAISE EXCEPTION 'Solicitud inmutable' USING ERRCODE='23514'; END IF;
 IF OLD.status<>'Pendiente' OR NEW.status NOT IN ('Aprobada','Rechazada') OR NEW.reviewer_id=OLD.requester_id THEN RAISE EXCEPTION 'Resolucion invalida' USING ERRCODE='23514'; END IF;
 SELECT * INTO u FROM users WHERE id=NEW.reviewer_id FOR SHARE;
 IF u.role<>'ADM' OR NOT u.is_active OR NEW.decision_key IS NULL OR length(btrim(NEW.review_reason))<3 THEN RAISE EXCEPTION 'Revisor invalido' USING ERRCODE='23514'; END IF;
 SELECT * INTO r FROM goods_receipts WHERE id=OLD.receipt_id FOR SHARE; SELECT * INTO l FROM purchase_order_lines WHERE id=r.line_id FOR UPDATE;
 SELECT r.quantity+COALESCE((SELECT sum(corrected_quantity-expected_quantity) FROM receipt_corrections WHERE receipt_id=r.id AND status='Aprobada'),0) INTO current_qty;
 IF current_qty<>OLD.expected_quantity THEN RAISE EXCEPTION 'Recepcion cambio desde solicitud' USING ERRCODE='23514'; END IF;
 NEW.reviewed_at:=clock_timestamp();
 IF NEW.status='Aprobada' THEN
  delta:=OLD.corrected_quantity-OLD.expected_quantity;
  IF l.received_quantity+delta<0 OR l.received_quantity+delta+l.cancelled_quantity>l.ordered_quantity THEN RAISE EXCEPTION 'Saldo de partida incompatible' USING ERRCODE='23514'; END IF;
  NEW.movement_id:=NEW.id;
  INSERT INTO stock_movements(id,material_id,kind,quantity,unit,reference,reason,actor_id,idempotency_key,correction_id)
   VALUES(NEW.id,l.material_id,CASE WHEN delta>0 THEN 'correccion_entrada' ELSE 'correccion_salida' END,abs(delta),NEW.unit,'CORRECCION-'||NEW.id,NEW.review_reason,NEW.reviewer_id,NEW.decision_key,NEW.id);
  UPDATE purchase_order_lines SET received_quantity=received_quantity+delta WHERE id=l.id;
 END IF;
 IF OLD.reopening_id IS NOT NULL THEN UPDATE purchase_order_reopenings SET closed_at=clock_timestamp() WHERE id=OLD.reopening_id; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_receipt_correction BEFORE INSERT OR UPDATE ON receipt_corrections FOR EACH ROW EXECUTE FUNCTION guard_receipt_correction();
CREATE TRIGGER preserve_receipt_correction BEFORE DELETE ON receipt_corrections FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER preserve_receipt_correction_truncate BEFORE TRUNCATE ON receipt_corrections FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER immutable_correction_operation BEFORE UPDATE OR DELETE ON receipt_correction_operations FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER immutable_correction_operation_truncate BEFORE TRUNCATE ON receipt_correction_operations FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
"""


# Versión vigente antes de esta migración. El downgrade debe recuperarla para
# que retroceder a 0007 no deje activo el permiso interno de las correcciones.
PREVIOUS_PURCHASE_LINE_FUNCTION = """
CREATE OR REPLACE FUNCTION guard_purchase_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE order_date date; activation timestamptz; base_unit text; active_material boolean;
BEGIN
 SELECT ordered_on,activated_at INTO order_date,activation FROM purchase_orders WHERE id=NEW.order_id FOR UPDATE;
 IF NOT FOUND OR (NEW.expected_on IS NOT NULL AND NEW.expected_on<order_date) THEN RAISE EXCEPTION 'Pedido o fecha prevista invalida' USING ERRCODE='23514'; END IF;
 IF TG_OP='INSERT' THEN
  SELECT unit,is_active INTO base_unit,active_material FROM materials WHERE id=NEW.material_id FOR SHARE;
  IF NOT FOUND OR NOT active_material OR NEW.unit IS DISTINCT FROM base_unit OR activation IS NOT NULL OR NEW.received_quantity<>0 OR NEW.cancelled_quantity<>0 OR NEW.last_received_at IS NOT NULL THEN RAISE EXCEPTION 'Partida inicial invalida' USING ERRCODE='23514'; END IF;
 ELSE
  IF (NEW.id,NEW.order_id,NEW.material_id,NEW.unit) IS DISTINCT FROM (OLD.id,OLD.order_id,OLD.material_id,OLD.unit)
   OR OLD.ordered_quantity<=OLD.received_quantity+OLD.cancelled_quantity OR NEW.cancelled_quantity<OLD.cancelled_quantity THEN
   RAISE EXCEPTION 'Partida cerrada o cambio no permitido' USING ERRCODE='23514'; END IF;
  IF (NEW.received_quantity,NEW.last_received_at) IS DISTINCT FROM (OLD.received_quantity,OLD.last_received_at) AND pg_trigger_depth()<2 THEN RAISE EXCEPTION 'Lo recibido solo cambia mediante una recepcion' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
"""


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM receipt_corrections")):
        raise RuntimeError("No degradar un esquema con correcciones")
    op.drop_constraint(op.f("fk_stock_movements_correction_id_receipt_corrections"), "stock_movements", type_="foreignkey")
    op.drop_column("stock_movements", "correction_id")
    op.drop_table("receipt_correction_operations"); op.drop_table("receipt_corrections")
    op.execute("DROP FUNCTION guard_receipt_correction()")
    op.drop_constraint(op.f("ck_stock_movements_movement_kind"), "stock_movements", type_="check")
    op.alter_column("stock_movements", "kind", type_=sa.String(14))
    op.create_check_constraint("movement_kind", "stock_movements", "kind IN ('entrada','salida','ajuste_entrada','ajuste_salida')")
    op.drop_constraint(op.f("ck_stock_movements_balance_equation"), "stock_movements", type_="check")
    op.create_check_constraint("balance_equation", "stock_movements", "(kind IN ('entrada','ajuste_entrada') AND balance_after=balance_before+quantity) OR (kind IN ('salida','ajuste_salida') AND balance_after=balance_before-quantity)")
    # Recuperar exactamente las funciones publicadas por las revisiones anteriores.
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    def load(name):
        spec = spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
        module = module_from_spec(spec); spec.loader.exec_module(module); return module
    op.execute(load("0006_adjustments").MOVEMENT_FUNCTION)
    op.execute(PREVIOUS_PURCHASE_LINE_FUNCTION)
    previous = load("0007_order_reopenings")
    source = Path(previous.__file__).read_text(encoding="utf-8")
    sql = source.split('op.execute("""', 1)[1].split('""")', 1)[0]
    # Solo reemplaza guard_order_reopening; los triggers existentes permanecen.
    function = sql.split("CREATE FUNCTION guard_order_reopening()", 1)[1].split("CREATE TRIGGER guard_order_reopening", 1)[0]
    op.execute("CREATE OR REPLACE FUNCTION guard_order_reopening()" + function)
