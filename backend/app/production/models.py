"""Productos sin stock físico y versiones inmutables de BOM de un nivel."""

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric, String, UniqueConstraint, func, text
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.materials.models import Unit


class FinishedProduct(Base):
    __tablename__ = "finished_products"
    __table_args__ = (
        CheckConstraint("sku ~ '^[A-Z0-9][A-Z0-9_-]{0,39}$'", name="sku_format"),
        CheckConstraint("name = btrim(name) AND name ~ '[^[:space:]]'", name="name_format"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    sku: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BomVersion(Base):
    __tablename__ = "bom_versions"
    __table_args__ = (
        UniqueConstraint("product_id", "version_number"),
        UniqueConstraint("product_id", "id", name="uq_bom_versions_product_and_id"),
        CheckConstraint("version_number > 0", name="version_positive"),
        Index("uq_bom_versions_active_product", "product_id", unique=True,
              postgresql_where=text("is_active")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("finished_products.id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lines: Mapped[list["BomLine"]] = relationship(
        back_populates="version", lazy="selectin", order_by="BomLine.material_id")


class BomLine(Base):
    __tablename__ = "bom_lines"
    __table_args__ = (
        UniqueConstraint("bom_version_id", "material_id"),
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3", name="quantity_valid"),
        CheckConstraint("unit <> 'pza' OR quantity = trunc(quantity)", name="whole_pieces"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    bom_version_id: Mapped[UUID] = mapped_column(ForeignKey("bom_versions.id"), index=True)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
    unit: Mapped[Unit] = mapped_column(SqlEnum(
        Unit, native_enum=False, create_constraint=True, name="bom_line_unit"))
    version: Mapped[BomVersion] = relationship(back_populates="lines")


class PlanStatus(str, Enum):
    planned = "Planificado"
    in_progress = "En proceso"
    completed = "Completado"
    cancelled = "Cancelado"


class ProductionPlan(Base):
    __tablename__ = "production_plans"
    __table_args__ = (
        ForeignKeyConstraint(["product_id", "bom_version_id"], ["bom_versions.product_id", "bom_versions.id"]),
        CheckConstraint("quantity BETWEEN 1 AND 2147483647", name="quantity_valid"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("finished_products.id"), index=True)
    bom_version_id: Mapped[UUID] = mapped_column()
    quantity: Mapped[int] = mapped_column(Integer)
    planned_on: Mapped[date] = mapped_column(Date)
    status: Mapped[PlanStatus] = mapped_column(SqlEnum(
        PlanStatus, values_callable=lambda choices: [choice.value for choice in choices],
        native_enum=False, create_constraint=True, name="plan_status"), server_default=PlanStatus.planned.value)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revision: Mapped[int] = mapped_column(BigInteger, server_default="0")


class PlanOperation(Base):
    __tablename__ = "production_plan_operations"

    key: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    operation: Mapped[str] = mapped_column(String(60))
    request: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)


class PlanChangeRequest(Base):
    __tablename__ = "production_plan_change_requests"
    __table_args__ = (
        CheckConstraint("action IN ('modify', 'cancel')", name="action_valid"),
        CheckConstraint("reviewer_id IS NULL OR reviewer_id <> requester_id", name="independent_reviewer"),
        CheckConstraint("""(status = 'Pendiente' AND reviewer_id IS NULL AND review_reason IS NULL AND reviewed_at IS NULL)
            OR (status IN ('Aprobada', 'Rechazada') AND reviewer_id IS NOT NULL
                AND review_reason IS NOT NULL AND reviewed_at IS NOT NULL)""", name="review_complete"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    plan_id: Mapped[UUID] = mapped_column(ForeignKey("production_plans.id"), index=True)
    action: Mapped[str] = mapped_column(String(6))
    expected_revision: Mapped[int] = mapped_column(BigInteger)
    proposed: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(9), server_default="Pendiente")
    requester_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_reason: Mapped[str | None] = mapped_column(String(300))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
