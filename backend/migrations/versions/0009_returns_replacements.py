"""Devoluciones físicas y reposiciones separadas según D19-D20."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic import op
import sqlalchemy as sa

revision = "0009_returns_replacements"
down_revision = "0008_receipt_corrections"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("supplier_returns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("receipt_id", sa.Uuid(), sa.ForeignKey("goods_receipts.id"), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False), sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False), sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), unique=True, nullable=False),
        sa.Column("movement_id", sa.Uuid(), sa.ForeignKey("stock_movements.id"), unique=True),
        sa.Column("returned_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.CheckConstraint("quantity>0 AND quantity<=999999999999.999 AND scale(quantity)<=3", name="quantity_valid"),
        sa.CheckConstraint("unit IN ('pza','kg','m') AND (unit<>'pza' OR quantity=trunc(quantity))", name="unit_valid"),
        sa.CheckConstraint("reference=btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        sa.CheckConstraint("reason=btrim(reason) AND char_length(reason)>=3 AND reason ~ '[^[:space:]]'", name="reason_valid"))
    op.create_index("ix_supplier_returns_receipt_id", "supplier_returns", ["receipt_id"])
    op.create_table("replacement_agreements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("return_id", sa.Uuid(), sa.ForeignKey("supplier_returns.id"), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False), sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False), sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("registered_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), unique=True, nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.CheckConstraint("quantity>0 AND quantity<=999999999999.999 AND scale(quantity)<=3", name="quantity_valid"),
        sa.CheckConstraint("unit IN ('pza','kg','m') AND (unit<>'pza' OR quantity=trunc(quantity))", name="unit_valid"),
        sa.CheckConstraint("reference=btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        sa.CheckConstraint("reason=btrim(reason) AND char_length(reason)>=3 AND reason ~ '[^[:space:]]'", name="reason_valid"))
    op.create_index("ix_replacement_agreements_return_id", "replacement_agreements", ["return_id"])
    op.create_table("replacement_receipts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("replacement_id", sa.Uuid(), sa.ForeignKey("replacement_agreements.id"), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False), sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False), sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), unique=True, nullable=False),
        sa.Column("movement_id", sa.Uuid(), sa.ForeignKey("stock_movements.id"), unique=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.CheckConstraint("quantity>0 AND quantity<=999999999999.999 AND scale(quantity)<=3", name="quantity_valid"),
        sa.CheckConstraint("unit IN ('pza','kg','m') AND (unit<>'pza' OR quantity=trunc(quantity))", name="unit_valid"),
        sa.CheckConstraint("reference=btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        sa.CheckConstraint("reason=btrim(reason) AND char_length(reason)>=3 AND reason ~ '[^[:space:]]'", name="reason_valid"))
    op.create_index("ix_replacement_receipts_replacement_id", "replacement_receipts", ["replacement_id"])
    op.add_column("stock_movements", sa.Column("supplier_return_id", sa.Uuid()))
    op.add_column("stock_movements", sa.Column("replacement_receipt_id", sa.Uuid()))
    op.create_foreign_key(op.f("fk_stock_movements_supplier_return_id_supplier_returns"), "stock_movements", "supplier_returns", ["supplier_return_id"], ["id"])
    op.create_foreign_key(op.f("fk_stock_movements_replacement_receipt_id_replacement_receipts"), "stock_movements", "replacement_receipts", ["replacement_receipt_id"], ["id"])
    op.create_unique_constraint(op.f("uq_stock_movements_supplier_return_id"), "stock_movements", ["supplier_return_id"])
    op.create_unique_constraint(op.f("uq_stock_movements_replacement_receipt_id"), "stock_movements", ["replacement_receipt_id"])
    op.drop_constraint(op.f("ck_stock_movements_movement_kind"), "stock_movements", type_="check")
    op.alter_column("stock_movements", "kind", type_=sa.String(20))
    op.create_check_constraint("movement_kind", "stock_movements", "kind IN ('entrada','salida','ajuste_entrada','ajuste_salida','correccion_entrada','correccion_salida','devolucion_proveedor','reposicion_proveedor')")
    op.drop_constraint(op.f("ck_stock_movements_balance_equation"), "stock_movements", type_="check")
    op.create_check_constraint("balance_equation", "stock_movements", "(kind IN ('entrada','ajuste_entrada','correccion_entrada','reposicion_proveedor') AND balance_after=balance_before+quantity) OR (kind IN ('salida','ajuste_salida','correccion_salida','devolucion_proveedor') AND balance_after=balance_before-quantity)")
    op.execute(MOVEMENT_FUNCTION)
    op.execute(DOMAIN_FUNCTIONS)


MOVEMENT_FUNCTION = """
CREATE OR REPLACE FUNCTION apply_stock_movement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u users%ROWTYPE; m materials%ROWTYPE; b stock_balances%ROWTYPE; a stock_adjustments%ROWTYPE;
 c receipt_corrections%ROWTYPE; sr supplier_returns%ROWTYPE; rr replacement_receipts%ROWTYPE;
 following numeric; origin_material uuid;
BEGIN
 SELECT * INTO u FROM users WHERE id=NEW.actor_id FOR SHARE;
 IF NOT FOUND OR NOT u.is_active OR u.role NOT IN ('ADM','ALM') THEN RAISE EXCEPTION 'Actor sin permiso' USING ERRCODE='23514'; END IF;
 IF NEW.kind IN ('ajuste_entrada','ajuste_salida') THEN
  SELECT * INTO a FROM stock_adjustments WHERE id=NEW.adjustment_id;
  IF pg_trigger_depth()<2 OR a.id IS NULL OR a.status<>'Pendiente' OR u.role<>'ADM' OR NEW.actor_id=a.requester_id
   OR NEW.material_id<>a.material_id OR NEW.quantity<>abs(a.counted_quantity-a.expected_quantity) OR NEW.unit<>a.unit
   OR NEW.kind<>(CASE WHEN a.counted_quantity>a.expected_quantity THEN 'ajuste_entrada' ELSE 'ajuste_salida' END)
   OR NEW.correction_id IS NOT NULL OR NEW.supplier_return_id IS NOT NULL OR NEW.replacement_receipt_id IS NOT NULL THEN RAISE EXCEPTION 'Ajuste no autorizado' USING ERRCODE='23514'; END IF;
 ELSIF NEW.kind IN ('correccion_entrada','correccion_salida') THEN
  SELECT * INTO c FROM receipt_corrections WHERE id=NEW.correction_id;
  SELECT l.material_id INTO origin_material FROM goods_receipts r JOIN purchase_order_lines l ON l.id=r.line_id WHERE r.id=c.receipt_id;
  IF pg_trigger_depth()<2 OR c.id IS NULL OR c.status<>'Pendiente' OR u.role<>'ADM' OR NEW.actor_id=c.requester_id
   OR NEW.quantity<>abs(c.corrected_quantity-c.expected_quantity) OR NEW.unit<>c.unit OR NEW.material_id<>origin_material
   OR NEW.adjustment_id IS NOT NULL OR NEW.supplier_return_id IS NOT NULL OR NEW.replacement_receipt_id IS NOT NULL
   OR NEW.kind<>(CASE WHEN c.corrected_quantity>c.expected_quantity THEN 'correccion_entrada' ELSE 'correccion_salida' END) THEN RAISE EXCEPTION 'Correccion no autorizada' USING ERRCODE='23514'; END IF;
 ELSIF NEW.kind='devolucion_proveedor' THEN
  SELECT * INTO sr FROM supplier_returns WHERE id=NEW.supplier_return_id;
  SELECT l.material_id INTO origin_material FROM goods_receipts r JOIN purchase_order_lines l ON l.id=r.line_id WHERE r.id=sr.receipt_id;
  IF pg_trigger_depth()<2 OR sr.id IS NULL OR NEW.actor_id<>sr.actor_id OR NEW.quantity<>sr.quantity OR NEW.unit<>sr.unit
   OR NEW.material_id<>origin_material OR NEW.adjustment_id IS NOT NULL OR NEW.correction_id IS NOT NULL OR NEW.replacement_receipt_id IS NOT NULL
   THEN RAISE EXCEPTION 'Devolucion no autorizada' USING ERRCODE='23514'; END IF;
 ELSIF NEW.kind='reposicion_proveedor' THEN
  SELECT * INTO rr FROM replacement_receipts WHERE id=NEW.replacement_receipt_id;
  SELECT l.material_id INTO origin_material FROM replacement_agreements ra JOIN supplier_returns sret ON sret.id=ra.return_id
   JOIN goods_receipts r ON r.id=sret.receipt_id JOIN purchase_order_lines l ON l.id=r.line_id WHERE ra.id=rr.replacement_id;
  IF pg_trigger_depth()<2 OR rr.id IS NULL OR NEW.actor_id<>rr.actor_id OR NEW.quantity<>rr.quantity OR NEW.unit<>rr.unit
   OR NEW.material_id<>origin_material OR NEW.adjustment_id IS NOT NULL OR NEW.correction_id IS NOT NULL OR NEW.supplier_return_id IS NOT NULL
   THEN RAISE EXCEPTION 'Reposicion no autorizada' USING ERRCODE='23514'; END IF;
 ELSIF NEW.kind NOT IN ('entrada','salida') OR NEW.adjustment_id IS NOT NULL OR NEW.correction_id IS NOT NULL
  OR NEW.supplier_return_id IS NOT NULL OR NEW.replacement_receipt_id IS NOT NULL THEN
  RAISE EXCEPTION 'Tipo de movimiento no permitido' USING ERRCODE='23514';
 END IF;
 SELECT * INTO m FROM materials WHERE id=NEW.material_id FOR UPDATE;
 IF NOT FOUND OR NOT m.is_active OR NEW.unit IS DISTINCT FROM m.unit THEN RAISE EXCEPTION 'Material incompatible' USING ERRCODE='23514'; END IF;
 IF NEW.quantity IS NULL OR NEW.quantity<=0 OR NEW.quantity>999999999999.999 OR scale(NEW.quantity)>3 OR (m.unit='pza' AND NEW.quantity<>trunc(NEW.quantity)) THEN RAISE EXCEPTION 'Cantidad invalida' USING ERRCODE='23514'; END IF;
 SELECT * INTO b FROM stock_balances WHERE material_id=NEW.material_id FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'Falta saldo' USING ERRCODE='23514'; END IF;
 IF NEW.adjustment_id IS NOT NULL AND b.version<>a.observed_version THEN RAISE EXCEPTION 'Conteo desactualizado' USING ERRCODE='23514'; END IF;
 following:=b.quantity+CASE WHEN NEW.kind IN ('entrada','ajuste_entrada','correccion_entrada','reposicion_proveedor') THEN NEW.quantity ELSE -NEW.quantity END;
 IF following<0 OR following>999999999999.999 THEN RAISE EXCEPTION 'Saldo fuera de rango' USING ERRCODE='23514'; END IF;
 NEW.balance_before:=b.quantity; NEW.balance_after:=following; NEW.stock_version:=b.version+1; NEW.occurred_at:=clock_timestamp();
 UPDATE stock_balances SET quantity=following,version=NEW.stock_version,updated_at=NEW.occurred_at WHERE material_id=NEW.material_id;
 RETURN NEW;
END $$;
"""


DOMAIN_FUNCTIONS = """
CREATE FUNCTION guard_supplier_return() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u users%ROWTYPE; r goods_receipts%ROWTYPE; effective numeric; already numeric;
BEGIN
 IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND OLD.movement_id IS NULL AND NEW.movement_id=OLD.id
  AND ROW(NEW.id,NEW.receipt_id,NEW.quantity,NEW.unit,NEW.reference,NEW.reason,NEW.actor_id,NEW.idempotency_key,NEW.returned_at)
   IS NOT DISTINCT FROM ROW(OLD.id,OLD.receipt_id,OLD.quantity,OLD.unit,OLD.reference,OLD.reason,OLD.actor_id,OLD.idempotency_key,OLD.returned_at) THEN RETURN NEW; END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Devolucion inmutable' USING ERRCODE='23514'; END IF;
 SELECT * INTO u FROM users WHERE id=NEW.actor_id FOR SHARE;
 SELECT * INTO r FROM goods_receipts WHERE id=NEW.receipt_id FOR UPDATE;
 SELECT r.quantity+COALESCE((SELECT sum(corrected_quantity-expected_quantity) FROM receipt_corrections WHERE receipt_id=r.id AND status='Aprobada'),0),
        COALESCE((SELECT sum(quantity) FROM supplier_returns WHERE receipt_id=r.id),0) INTO effective,already;
 IF r.id IS NULL OR NOT u.is_active OR u.role NOT IN ('ADM','ALM') OR NEW.unit<>r.unit OR already+NEW.quantity>effective OR NEW.movement_id IS NOT NULL
  THEN RAISE EXCEPTION 'Devolucion invalida' USING ERRCODE='23514'; END IF;
 NEW.returned_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE FUNCTION apply_supplier_return() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE material uuid;
BEGIN
 SELECT l.material_id INTO material FROM goods_receipts r JOIN purchase_order_lines l ON l.id=r.line_id WHERE r.id=NEW.receipt_id;
 INSERT INTO stock_movements(id,material_id,kind,quantity,unit,reference,reason,actor_id,idempotency_key,supplier_return_id)
 VALUES(NEW.id,material,'devolucion_proveedor',NEW.quantity,NEW.unit,NEW.reference,NEW.reason,NEW.actor_id,NEW.idempotency_key,NEW.id);
 UPDATE supplier_returns SET movement_id=NEW.id WHERE id=NEW.id; RETURN NULL;
END $$;
CREATE TRIGGER guard_supplier_return BEFORE INSERT OR UPDATE ON supplier_returns FOR EACH ROW EXECUTE FUNCTION guard_supplier_return();
CREATE TRIGGER apply_supplier_return AFTER INSERT ON supplier_returns FOR EACH ROW EXECUTE FUNCTION apply_supplier_return();
CREATE TRIGGER preserve_supplier_return BEFORE DELETE ON supplier_returns FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER preserve_supplier_return_truncate BEFORE TRUNCATE ON supplier_returns FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();

CREATE FUNCTION guard_replacement_agreement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u users%ROWTYPE; sr supplier_returns%ROWTYPE; agreed numeric;
BEGIN
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Reposicion inmutable' USING ERRCODE='23514'; END IF;
 SELECT * INTO u FROM users WHERE id=NEW.registered_by FOR SHARE;
 SELECT * INTO sr FROM supplier_returns WHERE id=NEW.return_id FOR UPDATE;
 SELECT COALESCE(sum(quantity),0) INTO agreed FROM replacement_agreements WHERE return_id=NEW.return_id;
 IF sr.id IS NULL OR NOT u.is_active OR u.role NOT IN ('ADM','COM') OR NEW.unit<>sr.unit OR agreed+NEW.quantity>sr.quantity
  THEN RAISE EXCEPTION 'Reposicion invalida' USING ERRCODE='23514'; END IF;
 NEW.registered_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE TRIGGER guard_replacement_agreement BEFORE INSERT OR UPDATE ON replacement_agreements FOR EACH ROW EXECUTE FUNCTION guard_replacement_agreement();
CREATE TRIGGER preserve_replacement_agreement BEFORE DELETE ON replacement_agreements FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER preserve_replacement_agreement_truncate BEFORE TRUNCATE ON replacement_agreements FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();

CREATE FUNCTION guard_replacement_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u users%ROWTYPE; ra replacement_agreements%ROWTYPE; received numeric;
BEGIN
 IF TG_OP='UPDATE' AND pg_trigger_depth()>1 AND OLD.movement_id IS NULL AND NEW.movement_id=OLD.id
  AND ROW(NEW.id,NEW.replacement_id,NEW.quantity,NEW.unit,NEW.reference,NEW.reason,NEW.actor_id,NEW.idempotency_key,NEW.received_at)
   IS NOT DISTINCT FROM ROW(OLD.id,OLD.replacement_id,OLD.quantity,OLD.unit,OLD.reference,OLD.reason,OLD.actor_id,OLD.idempotency_key,OLD.received_at) THEN RETURN NEW; END IF;
 IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Recepcion de reposicion inmutable' USING ERRCODE='23514'; END IF;
 SELECT * INTO u FROM users WHERE id=NEW.actor_id FOR SHARE;
 SELECT * INTO ra FROM replacement_agreements WHERE id=NEW.replacement_id FOR UPDATE;
 SELECT COALESCE(sum(quantity),0) INTO received FROM replacement_receipts WHERE replacement_id=NEW.replacement_id;
 IF ra.id IS NULL OR NOT u.is_active OR u.role NOT IN ('ADM','ALM') OR NEW.unit<>ra.unit OR received+NEW.quantity>ra.quantity OR NEW.movement_id IS NOT NULL
  THEN RAISE EXCEPTION 'Recepcion de reposicion invalida' USING ERRCODE='23514'; END IF;
 NEW.received_at:=clock_timestamp(); RETURN NEW;
END $$;
CREATE FUNCTION apply_replacement_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE material uuid;
BEGIN
 SELECT l.material_id INTO material FROM replacement_agreements ra JOIN supplier_returns sr ON sr.id=ra.return_id
  JOIN goods_receipts r ON r.id=sr.receipt_id JOIN purchase_order_lines l ON l.id=r.line_id WHERE ra.id=NEW.replacement_id;
 INSERT INTO stock_movements(id,material_id,kind,quantity,unit,reference,reason,actor_id,idempotency_key,replacement_receipt_id)
 VALUES(NEW.id,material,'reposicion_proveedor',NEW.quantity,NEW.unit,NEW.reference,NEW.reason,NEW.actor_id,NEW.idempotency_key,NEW.id);
 UPDATE replacement_receipts SET movement_id=NEW.id WHERE id=NEW.id; RETURN NULL;
END $$;
CREATE TRIGGER guard_replacement_receipt BEFORE INSERT OR UPDATE ON replacement_receipts FOR EACH ROW EXECUTE FUNCTION guard_replacement_receipt();
CREATE TRIGGER apply_replacement_receipt AFTER INSERT ON replacement_receipts FOR EACH ROW EXECUTE FUNCTION apply_replacement_receipt();
CREATE TRIGGER preserve_replacement_receipt BEFORE DELETE ON replacement_receipts FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
CREATE TRIGGER preserve_replacement_receipt_truncate BEFORE TRUNCATE ON replacement_receipts FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();

CREATE OR REPLACE FUNCTION guard_receipt_correction() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r goods_receipts%ROWTYPE; l purchase_order_lines%ROWTYPE; u users%ROWTYPE; current_qty numeric; delta numeric; rid uuid; returned numeric;
BEGIN
 IF TG_OP='INSERT' THEN
  SELECT * INTO u FROM users WHERE id=NEW.requester_id FOR SHARE; SELECT * INTO r FROM goods_receipts WHERE id=NEW.receipt_id FOR UPDATE;
  SELECT * INTO l FROM purchase_order_lines WHERE id=r.line_id FOR UPDATE;
  SELECT r.quantity+COALESCE((SELECT sum(corrected_quantity-expected_quantity) FROM receipt_corrections WHERE receipt_id=r.id AND status='Aprobada'),0),
         COALESCE((SELECT sum(quantity) FROM supplier_returns WHERE receipt_id=r.id),0) INTO current_qty,returned;
  IF u.role NOT IN ('ADM','ALM') OR NOT u.is_active OR r.id IS NULL OR NEW.unit<>r.unit OR NEW.expected_quantity<>current_qty OR NEW.corrected_quantity=current_qty
   OR NEW.corrected_quantity<returned OR NEW.corrected_quantity+(l.received_quantity-current_qty)+l.cancelled_quantity>l.ordered_quantity
   OR NEW.status<>'Pendiente' OR NEW.reviewer_id IS NOT NULL OR NEW.movement_id IS NOT NULL THEN RAISE EXCEPTION 'Solicitud de correccion invalida' USING ERRCODE='23514'; END IF;
  IF l.ordered_quantity=l.received_quantity+l.cancelled_quantity THEN
   SELECT id INTO rid FROM purchase_order_reopenings WHERE id=NEW.reopening_id AND order_id=l.order_id AND closed_at IS NULL FOR UPDATE;
   IF rid IS NULL THEN RAISE EXCEPTION 'Pedido cerrado requiere reapertura' USING ERRCODE='23514'; END IF;
  ELSIF NEW.reopening_id IS NOT NULL THEN RAISE EXCEPTION 'Reapertura no corresponde' USING ERRCODE='23514'; END IF;
  NEW.created_at:=clock_timestamp(); RETURN NEW;
 END IF;
 IF ROW(NEW.id,NEW.receipt_id,NEW.reopening_id,NEW.expected_quantity,NEW.corrected_quantity,NEW.unit,NEW.requester_id,NEW.reason,NEW.created_at)
  IS DISTINCT FROM ROW(OLD.id,OLD.receipt_id,OLD.reopening_id,OLD.expected_quantity,OLD.corrected_quantity,OLD.unit,OLD.requester_id,OLD.reason,OLD.created_at)
  THEN RAISE EXCEPTION 'Solicitud inmutable' USING ERRCODE='23514'; END IF;
 IF OLD.status<>'Pendiente' OR NEW.status NOT IN ('Aprobada','Rechazada') OR NEW.reviewer_id=OLD.requester_id THEN RAISE EXCEPTION 'Resolucion invalida' USING ERRCODE='23514'; END IF;
 SELECT * INTO u FROM users WHERE id=NEW.reviewer_id FOR SHARE;
 IF u.role<>'ADM' OR NOT u.is_active OR NEW.decision_key IS NULL OR length(btrim(NEW.review_reason))<3 THEN RAISE EXCEPTION 'Revisor invalido' USING ERRCODE='23514'; END IF;
 SELECT * INTO r FROM goods_receipts WHERE id=OLD.receipt_id FOR UPDATE; SELECT * INTO l FROM purchase_order_lines WHERE id=r.line_id FOR UPDATE;
 SELECT r.quantity+COALESCE((SELECT sum(corrected_quantity-expected_quantity) FROM receipt_corrections WHERE receipt_id=r.id AND status='Aprobada'),0),
        COALESCE((SELECT sum(quantity) FROM supplier_returns WHERE receipt_id=r.id),0) INTO current_qty,returned;
 IF current_qty<>OLD.expected_quantity OR OLD.corrected_quantity<returned THEN RAISE EXCEPTION 'Recepcion cambio desde solicitud' USING ERRCODE='23514'; END IF;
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
"""


def load(name):
    spec = spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = module_from_spec(spec); spec.loader.exec_module(module); return module


def downgrade():
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM supplier_returns")):
        raise RuntimeError("No degradar un esquema con devoluciones")
    # La función de correcciones 0009 depende de supplier_returns; recuperar la
    # versión 0008 antes de retirar las tablas del incremento.
    previous = load("0008_receipt_corrections")
    function = previous.CORRECTION_FUNCTIONS.split("CREATE FUNCTION guard_receipt_correction()", 1)[1].split("CREATE TRIGGER guard_receipt_correction", 1)[0]
    op.execute("CREATE OR REPLACE FUNCTION guard_receipt_correction()" + function)
    op.execute("DROP TRIGGER apply_replacement_receipt ON replacement_receipts")
    op.execute("DROP TRIGGER guard_replacement_receipt ON replacement_receipts")
    op.execute("DROP TRIGGER guard_replacement_agreement ON replacement_agreements")
    op.execute("DROP TRIGGER apply_supplier_return ON supplier_returns")
    op.execute("DROP TRIGGER guard_supplier_return ON supplier_returns")
    op.execute("DROP FUNCTION apply_replacement_receipt()")
    op.execute("DROP FUNCTION guard_replacement_receipt()")
    op.execute("DROP FUNCTION guard_replacement_agreement()")
    op.execute("DROP FUNCTION apply_supplier_return()")
    op.execute("DROP FUNCTION guard_supplier_return()")
    op.drop_constraint(op.f("fk_stock_movements_replacement_receipt_id_replacement_receipts"), "stock_movements", type_="foreignkey")
    op.drop_constraint(op.f("fk_stock_movements_supplier_return_id_supplier_returns"), "stock_movements", type_="foreignkey")
    op.drop_column("stock_movements", "replacement_receipt_id")
    op.drop_column("stock_movements", "supplier_return_id")
    op.drop_table("replacement_receipts"); op.drop_table("replacement_agreements"); op.drop_table("supplier_returns")
    op.drop_constraint(op.f("ck_stock_movements_movement_kind"), "stock_movements", type_="check")
    op.alter_column("stock_movements", "kind", type_=sa.String(18))
    op.create_check_constraint("movement_kind", "stock_movements", "kind IN ('entrada','salida','ajuste_entrada','ajuste_salida','correccion_entrada','correccion_salida')")
    op.drop_constraint(op.f("ck_stock_movements_balance_equation"), "stock_movements", type_="check")
    op.create_check_constraint("balance_equation", "stock_movements", "(kind IN ('entrada','ajuste_entrada','correccion_entrada') AND balance_after=balance_before+quantity) OR (kind IN ('salida','ajuste_salida','correccion_salida') AND balance_after=balance_before-quantity)")
    op.execute(previous.MOVEMENT_FUNCTION)
