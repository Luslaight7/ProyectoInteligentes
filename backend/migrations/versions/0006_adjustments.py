"""Conteos y ajustes autorizados sin modificar movimientos históricos."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0006_adjustments"
down_revision = "0005_purchasing"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("stock_adjustments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("material_id", sa.Uuid(), sa.ForeignKey("materials.id"), nullable=False),
        sa.Column("counted_quantity", sa.Numeric(), nullable=False),
        sa.Column("expected_quantity", sa.Numeric(), nullable=False),
        sa.Column("observed_version", sa.BigInteger(), nullable=False),
        sa.Column("unit", sa.String(3), nullable=False),
        sa.Column("reference", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("requester_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="Pendiente"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("reviewer_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("review_reason", sa.String(300)),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("decision_key", sa.Uuid(), unique=True),
        sa.Column("movement_id", sa.Uuid(), sa.ForeignKey("stock_movements.id"), unique=True),
        sa.CheckConstraint("counted_quantity >= 0 AND counted_quantity <= 999999999999.999 AND scale(counted_quantity) <= 3", name="count_valid"),
        sa.CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR counted_quantity = trunc(counted_quantity))", name="unit_valid"),
        sa.CheckConstraint("observed_version >= 0 AND expected_quantity >= 0 AND counted_quantity <> expected_quantity", name="snapshot_valid"),
        sa.CheckConstraint("status IN ('Pendiente','Aprobada','Rechazada')", name="status_valid"),
        sa.CheckConstraint("reviewer_id IS NULL OR reviewer_id <> requester_id", name="no_self_review"),
        sa.CheckConstraint("reference = btrim(reference) AND reference ~ '[^[:space:]]' AND char_length(reason) >= 3", name="reason_valid"),
    )
    op.create_index("ix_stock_adjustments_material_id", "stock_adjustments", ["material_id"])
    op.create_table("adjustment_operations",
        sa.Column("key", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("operation", sa.String(30), nullable=False),
        sa.Column("payload", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("result", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
    )
    op.add_column("stock_movements", sa.Column("adjustment_id", sa.Uuid()))
    op.create_foreign_key(op.f("fk_stock_movements_adjustment_id_stock_adjustments"), "stock_movements", "stock_adjustments", ["adjustment_id"], ["id"])
    op.create_unique_constraint(op.f("uq_stock_movements_adjustment_id"), "stock_movements", ["adjustment_id"])
    # op.f conserva el nombre ya normalizado; sin él Alembic aplicaría dos veces
    # la convención y buscaría ck_stock_movements_ck_stock_movements_...
    op.drop_constraint(op.f("ck_stock_movements_movement_kind"), "stock_movements", type_="check")
    op.alter_column("stock_movements", "kind", type_=sa.String(14))
    op.create_check_constraint("movement_kind", "stock_movements", "kind IN ('entrada','salida','ajuste_entrada','ajuste_salida')")
    op.drop_constraint(op.f("ck_stock_movements_balance_equation"), "stock_movements", type_="check")
    op.create_check_constraint("balance_equation", "stock_movements", "(kind IN ('entrada','ajuste_entrada') AND balance_after = balance_before + quantity) OR (kind IN ('salida','ajuste_salida') AND balance_after = balance_before - quantity)")
    op.execute(MOVEMENT_FUNCTION)
    op.execute("""
    CREATE FUNCTION guard_adjustment() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE b stock_balances%ROWTYPE; m materials%ROWTYPE; u users%ROWTYPE;
    BEGIN
      IF TG_OP = 'INSERT' THEN
        SELECT * INTO u FROM users WHERE id=NEW.requester_id FOR SHARE;
        IF NOT FOUND OR NOT u.is_active OR u.role NOT IN ('ADM','ALM') THEN
          RAISE EXCEPTION 'Solicitante sin permiso' USING ERRCODE='23514';
        END IF;
        SELECT * INTO m FROM materials WHERE id=NEW.material_id FOR UPDATE;
        SELECT * INTO b FROM stock_balances WHERE material_id=NEW.material_id FOR UPDATE;
        IF m.id IS NULL OR NOT m.is_active OR NEW.unit <> m.unit OR b.material_id IS NULL
          OR NEW.observed_version <> b.version OR NEW.expected_quantity <> b.quantity THEN
          RAISE EXCEPTION 'Conteo desactualizado o material incompatible' USING ERRCODE='23514';
        END IF;
        IF NEW.status <> 'Pendiente' OR NEW.reviewer_id IS NOT NULL OR NEW.review_reason IS NOT NULL
          OR NEW.reviewed_at IS NOT NULL OR NEW.movement_id IS NOT NULL OR NEW.decision_key IS NOT NULL THEN
          RAISE EXCEPTION 'Solicitud debe iniciar pendiente' USING ERRCODE='23514';
        END IF;
        NEW.created_at := clock_timestamp();
        RETURN NEW;
      END IF;
      IF OLD.status <> 'Pendiente' OR NEW.status NOT IN ('Aprobada','Rechazada') OR
        ROW(NEW.id,NEW.material_id,NEW.counted_quantity,NEW.expected_quantity,NEW.observed_version,
            NEW.unit,NEW.reference,NEW.reason,NEW.requester_id,NEW.created_at) IS DISTINCT FROM
        ROW(OLD.id,OLD.material_id,OLD.counted_quantity,OLD.expected_quantity,OLD.observed_version,
            OLD.unit,OLD.reference,OLD.reason,OLD.requester_id,OLD.created_at) THEN
        RAISE EXCEPTION 'Solicitud inmutable salvo resolucion unica' USING ERRCODE='23514';
      END IF;
      SELECT * INTO u FROM users WHERE id=NEW.reviewer_id FOR SHARE;
      IF NOT FOUND OR NOT u.is_active OR u.role <> 'ADM' OR NEW.reviewer_id=OLD.requester_id
        OR NEW.decision_key IS NULL OR NEW.review_reason IS NULL OR length(btrim(NEW.review_reason)) < 3 THEN
        RAISE EXCEPTION 'Resolucion requiere otro administrador y motivo' USING ERRCODE='23514';
      END IF;
      NEW.reviewed_at := clock_timestamp();
      IF NEW.status='Aprobada' THEN
        SELECT * INTO m FROM materials WHERE id=NEW.material_id FOR UPDATE;
        SELECT * INTO b FROM stock_balances WHERE material_id=NEW.material_id FOR UPDATE;
        IF NOT m.is_active OR m.unit <> NEW.unit OR b.version <> NEW.observed_version THEN
          RAISE EXCEPTION 'Conteo desactualizado o material inactivo' USING ERRCODE='23514';
        END IF;
        NEW.movement_id := NEW.id;
        INSERT INTO stock_movements (id,material_id,kind,quantity,unit,reference,reason,actor_id,idempotency_key,adjustment_id)
        VALUES (NEW.id,NEW.material_id,
          CASE WHEN NEW.counted_quantity > NEW.expected_quantity THEN 'ajuste_entrada' ELSE 'ajuste_salida' END,
          abs(NEW.counted_quantity-NEW.expected_quantity),NEW.unit,NEW.reference,NEW.review_reason,
          NEW.reviewer_id,NEW.decision_key,NEW.id);
      ELSE
        NEW.movement_id := NULL;
      END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER guard_adjustment BEFORE INSERT OR UPDATE ON stock_adjustments
      FOR EACH ROW EXECUTE FUNCTION guard_adjustment();
    CREATE TRIGGER preserve_adjustment BEFORE DELETE ON stock_adjustments
      FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
    CREATE TRIGGER preserve_adjustment_truncate BEFORE TRUNCATE ON stock_adjustments
      FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
    CREATE TRIGGER immutable_adjustment_operation BEFORE UPDATE OR DELETE ON adjustment_operations
      FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
    CREATE TRIGGER immutable_adjustment_operation_truncate BEFORE TRUNCATE ON adjustment_operations
      FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
    """)


# La validación SQL es independiente de FastAPI: un ajuste solo puede nacer
# dentro del trigger de resolución, con el solicitante y el conteo originales.
MOVEMENT_FUNCTION = """
CREATE OR REPLACE FUNCTION apply_stock_movement() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE u users%ROWTYPE; m materials%ROWTYPE; b stock_balances%ROWTYPE;
        a stock_adjustments%ROWTYPE; following numeric;
BEGIN
  SELECT * INTO u FROM users WHERE id=NEW.actor_id FOR SHARE;
  IF NOT FOUND OR NOT u.is_active OR u.role NOT IN ('ADM','ALM') THEN
    RAISE EXCEPTION 'Actor sin permiso para mover existencias' USING ERRCODE='23514';
  END IF;
  IF NEW.kind IN ('ajuste_entrada','ajuste_salida') THEN
    SELECT * INTO a FROM stock_adjustments WHERE id=NEW.adjustment_id;
    IF pg_trigger_depth() < 2 OR a.id IS NULL OR a.status <> 'Pendiente'
      OR u.role <> 'ADM' OR NEW.actor_id=a.requester_id OR NEW.material_id<>a.material_id
      OR NEW.quantity<>abs(a.counted_quantity-a.expected_quantity) OR NEW.unit<>a.unit
      OR NEW.kind <> (CASE WHEN a.counted_quantity>a.expected_quantity THEN 'ajuste_entrada' ELSE 'ajuste_salida' END) THEN
      RAISE EXCEPTION 'Ajuste requiere resolucion autorizada' USING ERRCODE='23514';
    END IF;
  ELSIF NEW.kind NOT IN ('entrada','salida') OR NEW.kind IS NULL OR NEW.adjustment_id IS NOT NULL THEN
    RAISE EXCEPTION 'Tipo de movimiento no permitido' USING ERRCODE='23514';
  END IF;
  SELECT * INTO m FROM materials WHERE id=NEW.material_id FOR UPDATE;
  IF NOT FOUND OR NOT m.is_active OR NEW.unit IS DISTINCT FROM m.unit THEN
    RAISE EXCEPTION 'Material inexistente, inactivo o unidad incompatible' USING ERRCODE='23514';
  END IF;
  IF NEW.quantity IS NULL OR NOT (NEW.quantity>0 AND NEW.quantity<=999999999999.999 AND scale(NEW.quantity)<=3)
    OR (m.unit='pza' AND NEW.quantity<>trunc(NEW.quantity)) THEN
    RAISE EXCEPTION 'Cantidad invalida; no se permite redondeo' USING ERRCODE='23514';
  END IF;
  SELECT * INTO b FROM stock_balances WHERE material_id=NEW.material_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Falta registro de existencias' USING ERRCODE='23514';
  END IF;
  IF NEW.adjustment_id IS NOT NULL AND b.version<>a.observed_version THEN
    RAISE EXCEPTION 'Conteo desactualizado' USING ERRCODE='23514';
  END IF;
  following := b.quantity + CASE WHEN NEW.kind IN ('entrada','ajuste_entrada') THEN NEW.quantity ELSE -NEW.quantity END;
  IF following<0 OR following>999999999999.999 THEN
    RAISE EXCEPTION 'Saldo fuera de rango; movimiento rechazado' USING ERRCODE='23514';
  END IF;
  NEW.balance_before := b.quantity; NEW.balance_after := following;
  NEW.stock_version := b.version+1; NEW.occurred_at := clock_timestamp();
  UPDATE stock_balances SET quantity=following, version=NEW.stock_version, updated_at=NEW.occurred_at WHERE material_id=NEW.material_id;
  RETURN NEW;
END $$;
"""


def downgrade():
    # No borrar ajustes aplicados ni transformar su historial en consumo ordinario.
    bind = op.get_bind()
    if bind.scalar(sa.text("SELECT count(*) FROM stock_adjustments")):
        raise RuntimeError("No degradar un esquema con solicitudes de ajuste")
    op.drop_constraint(op.f("fk_stock_movements_adjustment_id_stock_adjustments"), "stock_movements", type_="foreignkey")
    op.drop_column("stock_movements", "adjustment_id")
    op.drop_table("adjustment_operations")
    op.drop_table("stock_adjustments")
    op.execute("DROP FUNCTION guard_adjustment()")
    # Restaurar la función publicada por 0004, sin modificar aquella migración.
    from pathlib import Path
    original = Path(__file__).with_name("0004_inventory.py").read_text(encoding="utf-8")
    function = original.split("CREATE FUNCTION apply_stock_movement()", 1)[1].split("CREATE TRIGGER apply_stock_movement", 1)[0]
    op.execute("CREATE OR REPLACE FUNCTION apply_stock_movement()" + function)
    op.drop_constraint(op.f("ck_stock_movements_movement_kind"), "stock_movements", type_="check")
    op.alter_column("stock_movements", "kind", type_=sa.String(7))
    op.create_check_constraint("movement_kind", "stock_movements", "kind IN ('entrada','salida')")
    op.drop_constraint(op.f("ck_stock_movements_balance_equation"), "stock_movements", type_="check")
    op.create_check_constraint("balance_equation", "stock_movements", "(kind = 'entrada' AND balance_after = balance_before + quantity) OR (kind = 'salida' AND balance_after = balance_before - quantity)")
