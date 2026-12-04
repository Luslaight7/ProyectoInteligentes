"""Pedidos por partidas; cantidades solicitadas, recibidas y canceladas separadas."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, FetchedValue, ForeignKey, Index, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB

from app.database import Base


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9][A-Z0-9_-]{0,39}$'", name="code_format"),
        CheckConstraint("name = btrim(name) AND name ~ '[^[:space:]]'", name="name_format"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (CheckConstraint("external_reference = btrim(external_reference) AND external_reference ~ '[^[:space:]]'", name="reference_valid"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    external_reference: Mapped[str] = mapped_column(String(100), unique=True)
    supplier_id: Mapped[UUID] = mapped_column(ForeignKey("suppliers.id"))
    supplier_name: Mapped[str] = mapped_column(String(120))  # Nombre al registrar: trazabilidad.
    ordered_on: Mapped[date] = mapped_column(Date)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PurchaseLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        CheckConstraint("unit IN ('pza', 'kg', 'm')", name="unit_valid"),
        CheckConstraint("ordered_quantity > 0 AND ordered_quantity <= 999999999999.999 AND scale(ordered_quantity) <= 3", name="ordered_valid"),
        CheckConstraint("received_quantity >= 0 AND cancelled_quantity >= 0 AND received_quantity + cancelled_quantity <= ordered_quantity AND scale(received_quantity) <= 3 AND scale(cancelled_quantity) <= 3", name="balances_valid"),
        CheckConstraint("unit <> 'pza' OR (ordered_quantity = trunc(ordered_quantity) AND received_quantity = trunc(received_quantity) AND cancelled_quantity = trunc(cancelled_quantity))", name="whole_pieces"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"))
    unit: Mapped[str] = mapped_column(String(3))
    ordered_quantity: Mapped[Decimal] = mapped_column(Numeric())
    received_quantity: Mapped[Decimal] = mapped_column(Numeric(), server_default="0")
    cancelled_quantity: Mapped[Decimal] = mapped_column(Numeric(), server_default="0")
    expected_on: Mapped[date | None] = mapped_column(Date)
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GoodsReceipt(Base):
    __tablename__ = "goods_receipts"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("unit IN ('pza', 'kg', 'm') AND (unit <> 'pza' OR quantity = trunc(quantity))", name="unit_valid"),
        CheckConstraint("reference = btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    line_id: Mapped[UUID] = mapped_column(ForeignKey("purchase_order_lines.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(300))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    movement_id: Mapped[UUID] = mapped_column(ForeignKey("stock_movements.id"), unique=True, server_default=FetchedValue())
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class PurchaseEvent(Base):
    """Registro inmutable de acción y resultado para auditar y reconocer reintentos."""
    __tablename__ = "purchase_events"
    idempotency_key: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[UUID] = mapped_column()
    request: Mapped[dict] = mapped_column(JSONB)
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class OrderReopening(Base):
    """Ventana administrativa: no cambia cantidades ni habilita recepciones."""
    __tablename__ = "purchase_order_reopenings"
    __table_args__ = (
        CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'",
                        name="reason_valid"),
        Index("uq_purchase_order_reopenings_active", "order_id", unique=True,
              postgresql_where=text("closed_at IS NULL")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("purchase_orders.id"), index=True)
    opened_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(300))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReceiptCorrection(Base):
    __tablename__ = "receipt_corrections"
    __table_args__ = (
        CheckConstraint("expected_quantity >= 0 AND corrected_quantity >= 0 AND corrected_quantity <> expected_quantity AND scale(expected_quantity) <= 3 AND scale(corrected_quantity) <= 3", name="quantities_valid"),
        CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR (expected_quantity=trunc(expected_quantity) AND corrected_quantity=trunc(corrected_quantity)))", name="unit_valid"),
        CheckConstraint("status IN ('Pendiente','Aprobada','Rechazada')", name="status_valid"),
        CheckConstraint("reviewer_id IS NULL OR reviewer_id <> requester_id", name="no_self_review"),
        CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
        Index("uq_receipt_corrections_pending", "receipt_id", unique=True,
              postgresql_where=text("status = 'Pendiente'")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    receipt_id: Mapped[UUID] = mapped_column(ForeignKey("goods_receipts.id"), index=True)
    reopening_id: Mapped[UUID | None] = mapped_column(ForeignKey("purchase_order_reopenings.id"), unique=True)
    expected_quantity: Mapped[Decimal] = mapped_column(Numeric())
    corrected_quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[str] = mapped_column(String(3))
    requester_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(10), server_default="Pendiente")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_reason: Mapped[str | None] = mapped_column(String(300))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_key: Mapped[UUID | None] = mapped_column(unique=True)
    movement_id: Mapped[UUID | None] = mapped_column(ForeignKey("stock_movements.id", use_alter=True), unique=True)


class CorrectionOperation(Base):
    __tablename__ = "receipt_correction_operations"
    key: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    status_code: Mapped[int] = mapped_column()


class SupplierReturn(Base):
    """Salida física al proveedor; no altera lo recibido en el pedido."""
    __tablename__ = "supplier_returns"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR quantity=trunc(quantity))", name="unit_valid"),
        CheckConstraint("reference=btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        CheckConstraint("reason=btrim(reason) AND char_length(reason)>=3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    receipt_id: Mapped[UUID] = mapped_column(ForeignKey("goods_receipts.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(300))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    movement_id: Mapped[UUID | None] = mapped_column(ForeignKey("stock_movements.id", use_alter=True), unique=True, server_default=FetchedValue())
    returned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class ReplacementAgreement(Base):
    """Compromiso registrado manualmente; por sí solo no mueve stock."""
    __tablename__ = "replacement_agreements"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR quantity=trunc(quantity))", name="unit_valid"),
        CheckConstraint("reference=btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        CheckConstraint("reason=btrim(reason) AND char_length(reason)>=3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    return_id: Mapped[UUID] = mapped_column(ForeignKey("supplier_returns.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(300))
    registered_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class ReplacementReceipt(Base):
    """Entrada física parcial o total de una reposición registrada."""
    __tablename__ = "replacement_receipts"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR quantity=trunc(quantity))", name="unit_valid"),
        CheckConstraint("reference=btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        CheckConstraint("reason=btrim(reason) AND char_length(reason)>=3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    replacement_id: Mapped[UUID] = mapped_column(ForeignKey("replacement_agreements.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(300))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    movement_id: Mapped[UUID | None] = mapped_column(ForeignKey("stock_movements.id", use_alter=True), unique=True, server_default=FetchedValue())
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
