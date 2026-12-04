"""Contratos estrictos para productos y BOM completas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
import re

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, computed_field, field_validator, model_validator

from app.materials.models import Unit
from app.production.models import PlanStatus
from app.schemas import InputModel

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class ProductCreate(InputModel):
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,39}$", max_length=40)
    name: Name


class ProductUpdate(InputModel):
    name: Name | None = None
    is_active: StrictBool | None = None
    reason: Reason

    @model_validator(mode="after")
    def explicit_changes(self):
        changes = self.model_fields_set - {"reason"}
        if not changes or any(getattr(self, key) is None for key in changes):
            raise ValueError("Indicar nombre o estado activo, sin valores null")
        return self


class ProductView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sku: str
    name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BomLineCreate(InputModel):
    material_id: UUID
    quantity: Decimal = Field(gt=0, le=Decimal("999999999999.999"))
    unit: Unit

    @field_validator("quantity", mode="before")
    @classmethod
    def exact_decimal(cls, value):
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise ValueError('Enviar la cantidad como texto decimal ("2.500") o entero, sin float')
        raw = str(value)
        if len(raw) > 16 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", raw):
            raise ValueError("Cantidad positiva con hasta tres decimales, sin redondeo")
        return Decimal(raw)

    @model_validator(mode="after")
    def whole_pieces(self):
        if self.unit == Unit.pza and self.quantity != self.quantity.to_integral_value():
            raise ValueError("Las piezas deben ser enteras")
        return self


class BomCreate(InputModel):
    lines: list[BomLineCreate] = Field(min_length=1, max_length=100)
    reason: Reason

    @model_validator(mode="after")
    def unique_materials(self):
        ids = [line.material_id for line in self.lines]
        if len(ids) != len(set(ids)):
            raise ValueError("Un material no puede repetirse en la misma BOM")
        return self


class BomActivation(InputModel):
    reason: Reason


class BomLineView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    material_id: UUID
    quantity: Decimal
    unit: Unit


class BomView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    product_id: UUID
    version_number: int
    is_active: bool
    created_by: UUID
    created_at: datetime
    sealed_at: datetime
    activated_by: UUID | None
    activated_at: datetime | None
    lines: list[BomLineView]


PlanQuantity = Annotated[int, Field(strict=True, ge=1, le=2147483647)]


class PlanCreate(InputModel):
    product_id: UUID
    quantity: PlanQuantity
    planned_on: date
    reason: Reason


class PlanChanges(InputModel):
    quantity: PlanQuantity | None = None
    planned_on: date | None = None
    bom_version_id: UUID | None = None

    @model_validator(mode="after")
    def explicit_changes(self):
        changes = self.model_fields_set - {"reason"}
        if not changes or any(getattr(self, field) is None for field in changes):
            raise ValueError("Indicar cantidad, fecha o versión de BOM, sin valores null")
        return self


class PlanUpdate(PlanChanges):
    reason: Reason


class PlanTransition(InputModel):
    reason: Reason


class PlanRequirement(BaseModel):
    material_id: UUID
    unit: Unit
    quantity_per_product: Decimal
    required_quantity: Decimal
    consumed_quantity: Decimal = Decimal(0)

    @computed_field
    @property
    def pending_quantity(self) -> Decimal:
        return max(Decimal(0), self.required_quantity - self.consumed_quantity)

    @computed_field
    @property
    def excess_quantity(self) -> Decimal:
        return max(Decimal(0), self.consumed_quantity - self.required_quantity)


class PlanView(BaseModel):
    id: UUID
    product_id: UUID
    bom_version_id: UUID
    bom_version_number: int
    quantity: int
    planned_on: date
    status: PlanStatus
    created_by: UUID
    created_at: datetime
    requirements: list[PlanRequirement]


class PlanChangeCreate(InputModel):
    action: Literal["modify", "cancel"]
    changes: PlanChanges | None = None
    reason: Reason

    @model_validator(mode="after")
    def validate_action(self):
        if (self.action == "modify") != (self.changes is not None):
            raise ValueError("Incluye cambios al modificar y omítelos al cancelar")
        return self


class PlanChangeReview(InputModel):
    reason: Reason


class PlanChangeView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    plan_id: UUID
    action: Literal["modify", "cancel"]
    expected_revision: int
    proposed: dict
    reason: str
    status: Literal["Pendiente", "Aprobada", "Rechazada"]
    requester_id: UUID
    created_at: datetime
    reviewer_id: UUID | None
    review_reason: str | None
    reviewed_at: datetime | None
