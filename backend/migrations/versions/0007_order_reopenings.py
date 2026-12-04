"""Reapertura administrativa para revisar correcciones, sin mover stock."""
from alembic import op
import sqlalchemy as sa

revision = "0007_order_reopenings"
down_revision = "0006_adjustments"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("purchase_order_reopenings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("purchase_orders.id"), nullable=False),
        sa.Column("opened_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"))
    op.create_index("ix_purchase_order_reopenings_order_id", "purchase_order_reopenings", ["order_id"])
    op.create_index("uq_purchase_order_reopenings_active", "purchase_order_reopenings", ["order_id"],
                    unique=True, postgresql_where=sa.text("closed_at IS NULL"))
    op.execute("""
    CREATE FUNCTION guard_order_reopening() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE actor_role text; actor_active boolean; activation timestamptz;
    BEGIN
      IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'La reapertura es inmutable hasta el flujo de correccion' USING ERRCODE='23514';
      END IF;
      SELECT role, is_active INTO actor_role, actor_active FROM users WHERE id=NEW.opened_by FOR SHARE;
      IF NOT FOUND OR NOT actor_active OR actor_role <> 'ADM' THEN
        RAISE EXCEPTION 'Reapertura requiere administrador activo' USING ERRCODE='23514';
      END IF;
      SELECT activated_at INTO activation FROM purchase_orders WHERE id=NEW.order_id FOR UPDATE;
      IF NOT FOUND OR activation IS NULL
        OR EXISTS (SELECT 1 FROM purchase_order_lines WHERE order_id=NEW.order_id
                   AND ordered_quantity > received_quantity + cancelled_quantity)
        OR NOT EXISTS (SELECT 1 FROM goods_receipts r JOIN purchase_order_lines l ON l.id=r.line_id
                       WHERE l.order_id=NEW.order_id)
        OR NEW.closed_at IS NOT NULL THEN
        RAISE EXCEPTION 'Pedido no cerrado con recepciones' USING ERRCODE='23514';
      END IF;
      NEW.opened_at := clock_timestamp();
      RETURN NEW;
    END $$;
    CREATE TRIGGER guard_order_reopening BEFORE INSERT OR UPDATE ON purchase_order_reopenings
      FOR EACH ROW EXECUTE FUNCTION guard_order_reopening();
    CREATE TRIGGER preserve_order_reopening BEFORE DELETE ON purchase_order_reopenings
      FOR EACH ROW EXECUTE FUNCTION immutable_stock_movement();
    CREATE TRIGGER preserve_order_reopening_truncate BEFORE TRUNCATE ON purchase_order_reopenings
      FOR EACH STATEMENT EXECUTE FUNCTION immutable_stock_movement();
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM purchase_order_reopenings")):
        raise RuntimeError("No degradar un esquema con reaperturas registradas")
    op.drop_table("purchase_order_reopenings")
    op.execute("DROP FUNCTION guard_order_reopening()")
