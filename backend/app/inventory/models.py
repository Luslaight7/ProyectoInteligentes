"""Decimales exactos sin escala SQL que redondee entradas inválidas."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, FetchedValue, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.materials.models import Unit

MAX_QUANTITY = Decimal("999999999999.999")  # Capacidad técnica inicial, no cobertura ni reserva.


class MovementKind(str, Enum):
    entrada = "entrada"
    salida = "salida"
    ajuste_entrada = "ajuste_entrada"
    ajuste_salida = "ajuste_salida"
    correccion_entrada = "correccion_entrada"
    correccion_salida = "correccion_salida"
    devolucion_proveedor = "devolucion_proveedor"
    reposicion_proveedor = "reposicion_proveedor"


class StockBalance(Base):
    __tablename__ = "stock_balances"
    __table_args__ = (
        CheckConstraint("quantity >= 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("version >= 0", name="version_valid"),
    )
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(), server_default="0")
    version: Mapped[int] = mapped_column(BigInteger, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        UniqueConstraint("material_id", "stock_version", name="uq_stock_movements_material_version"),
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("unit <> 'pza' OR quantity = trunc(quantity)", name="whole_pieces"),
        CheckConstraint("balance_before >= 0 AND balance_after >= 0 AND balance_after <= 999999999999.999", name="balances_valid"),
        CheckConstraint("(kind IN ('entrada','ajuste_entrada','correccion_entrada','reposicion_proveedor') AND balance_after = balance_before + quantity) OR (kind IN ('salida','ajuste_salida','correccion_salida','devolucion_proveedor') AND balance_after = balance_before - quantity)", name="balance_equation"),
        CheckConstraint("stock_version > 0", name="version_valid"),
        CheckConstraint("reference = btrim(reference) AND reference ~ '[^[:space:]]'", name="reference_valid"),
        CheckConstraint("reason = btrim(reason) AND char_length(reason) >= 3 AND reason ~ '[^[:space:]]'", name="reason_valid"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    adjustment_id: Mapped[UUID | None] = mapped_column(ForeignKey("stock_adjustments.id", use_alter=True), unique=True)
    correction_id: Mapped[UUID | None] = mapped_column(ForeignKey("receipt_corrections.id", use_alter=True), unique=True)
    supplier_return_id: Mapped[UUID | None] = mapped_column(ForeignKey("supplier_returns.id", use_alter=True), unique=True)
    replacement_receipt_id: Mapped[UUID | None] = mapped_column(ForeignKey("replacement_receipts.id", use_alter=True), unique=True)
    production_plan_id: Mapped[UUID | None] = mapped_column(ForeignKey("production_plans.id"), index=True)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), index=True)
    kind: Mapped[MovementKind] = mapped_column(SqlEnum(MovementKind, native_enum=False, create_constraint=True, name="movement_kind"))
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[Unit] = mapped_column(SqlEnum(Unit, native_enum=False, create_constraint=True, name="movement_unit"))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(300))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[UUID] = mapped_column(unique=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    # El trigger calcula estos valores y RETURNING los entrega al ORM.
    balance_before: Mapped[Decimal] = mapped_column(Numeric(), server_default=FetchedValue())
    balance_after: Mapped[Decimal] = mapped_column(Numeric(), server_default=FetchedValue())
    stock_version: Mapped[int] = mapped_column(BigInteger, server_default=FetchedValue())
