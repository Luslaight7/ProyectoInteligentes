"""Ficha del material y unidad base; no representa un saldo físico."""

from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, func
from sqlalchemy import Enum as SqlEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Unit(str, Enum):
    pza = "pza"
    kg = "kg"
    m = "m"


class Material(Base):
    __tablename__ = "materials"
    __table_args__ = (
        CheckConstraint("sku ~ '^[A-Z0-9][A-Z0-9_-]{0,39}$'", name="sku_format"),
        CheckConstraint("name = btrim(name) AND name ~ '[^[:space:]]'", name="name_format"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    sku: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[Unit] = mapped_column(SqlEnum(
        Unit, native_enum=False, create_constraint=True, name="material_unit"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
