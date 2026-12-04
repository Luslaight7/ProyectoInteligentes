from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Adjustment(Base):
    __tablename__ = "stock_adjustments"
    __table_args__ = (
        CheckConstraint("counted_quantity >= 0 AND counted_quantity <= 999999999999.999 AND scale(counted_quantity) <= 3", name="count_valid"),
        CheckConstraint("unit IN ('pza','kg','m') AND (unit <> 'pza' OR counted_quantity = trunc(counted_quantity))", name="unit_valid"),
        CheckConstraint("observed_version >= 0 AND expected_quantity >= 0 AND counted_quantity <> expected_quantity", name="snapshot_valid"),
        CheckConstraint("status IN ('Pendiente','Aprobada','Rechazada')", name="status_valid"),
        CheckConstraint("reviewer_id IS NULL OR reviewer_id <> requester_id", name="no_self_review"),
        CheckConstraint("reference = btrim(reference) AND reference ~ '[^[:space:]]' AND char_length(reason) >= 3", name="reason_valid"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), index=True)
    counted_quantity: Mapped[Decimal] = mapped_column(Numeric())
    expected_quantity: Mapped[Decimal] = mapped_column(Numeric())
    observed_version: Mapped[int] = mapped_column(BigInteger)
    unit: Mapped[str] = mapped_column(String(3))
    reference: Mapped[str] = mapped_column(String(100))
    reason: Mapped[str] = mapped_column(String(300))
    requester_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10), server_default="Pendiente")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_reason: Mapped[str | None] = mapped_column(String(300))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_key: Mapped[UUID | None] = mapped_column(unique=True)
    movement_id: Mapped[UUID | None] = mapped_column(ForeignKey("stock_movements.id", use_alter=True), unique=True)


class AdjustmentOperation(Base):
    __tablename__ = "adjustment_operations"
    key: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    status_code: Mapped[int] = mapped_column()
