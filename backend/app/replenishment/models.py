"""Persistencia de abastecimiento y seguimiento por material."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class ReplenishmentSettings(Base):
    __tablename__ = "material_replenishment_settings"
    __table_args__ = (
        CheckConstraint("coverage_days BETWEEN 0 AND 3650", name="coverage_valid"),
        CheckConstraint("manual_lead_days BETWEEN 0 AND 3650", name="lead_valid"),
        CheckConstraint("minimum_stock BETWEEN 0 AND 999999999999.999 AND scale(minimum_stock) <= 3",
                        name="minimum_valid"),
        CheckConstraint("z > 0 AND z <= 99.999 AND scale(z) <= 3", name="z_valid"),
    )

    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), primary_key=True)
    coverage_days: Mapped[int | None] = mapped_column(Integer)
    manual_lead_days: Mapped[int | None] = mapped_column(Integer)
    minimum_stock: Mapped[Decimal | None] = mapped_column(Numeric())
    z: Mapped[Decimal | None] = mapped_column(Numeric())


class ForecastPublication(Base):
    __tablename__ = "replenishment_forecast_publications"
    __table_args__ = (
        CheckConstraint("source IN ('operational','simulation')", name="source_valid"),
        CheckConstraint("(product_id IS NOT NULL) <> (material_id IS NOT NULL)", name="exactly_one_series"),
        Index("ix_replenishment_forecast_scope", "source", "cutoff_on"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    product_id: Mapped[UUID | None] = mapped_column(ForeignKey("finished_products.id"))
    material_id: Mapped[UUID | None] = mapped_column(ForeignKey("materials.id"))
    source: Mapped[str] = mapped_column(String(11))
    cutoff_on: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSONB)
    published_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class MaterialHistoryPublication(Base):
    __tablename__ = "replenishment_material_history"
    __table_args__ = (
        CheckConstraint("extract(day from month) = 1", name="month_start"),
        Index("ix_replenishment_history_month_material", "month", "material_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"))
    month: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSONB)
    published_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class RecommendationCase(Base):
    __tablename__ = "replenishment_cases"
    __table_args__ = (
        UniqueConstraint("material_id", "horizon", name="uq_replenishment_cases_material_horizon"),
        CheckConstraint("horizon BETWEEN 1 AND 90", name="horizon_valid"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), index=True)
    horizon: Mapped[int] = mapped_column(Integer)


class RecommendationEvent(Base):
    __tablename__ = "replenishment_case_events"
    __table_args__ = (
        CheckConstraint("action IN ('revision','link','postpone','discard','resume')", name="action_valid"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("replenishment_cases.id"), index=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(8))
    request: Mapped[dict] = mapped_column(JSONB)
    result: Mapped[dict] = mapped_column(JSONB)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class RecommendationLink(Base):
    __tablename__ = "replenishment_order_links"
    __table_args__ = (
        CheckConstraint("quantity > 0 AND quantity <= 999999999999.999 AND scale(quantity) <= 3",
                        name="quantity_valid"),
    )

    line_id: Mapped[UUID] = mapped_column(ForeignKey("purchase_order_lines.id"), primary_key=True)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("replenishment_cases.id"), index=True)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("replenishment_case_events.id"), unique=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric())
