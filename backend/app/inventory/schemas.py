"""Cantidades JSON como texto decimal o entero: nunca float binario."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
import re

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.inventory.models import MAX_QUANTITY, MovementKind
from app.materials.models import Unit
from app.materials.schemas import Reason
from app.schemas import InputModel


class MaterialMovementInput(InputModel):
    material_id: UUID
    quantity: Decimal = Field(gt=0, le=MAX_QUANTITY, description='Cantidad exacta, por ejemplo "12.375" o "10"; hasta tres decimales')
    unit: Unit
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    reason: Reason

    @field_validator("quantity", mode="before")
    @classmethod
    def exact_decimal(cls, value):
        if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
            raise ValueError('Enviar la cantidad como texto decimal ("12.375") o entero, sin float')
        raw = str(value)
        if len(raw) > 16 or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", raw):
            raise ValueError("Cantidad positiva con hasta tres decimales, sin redondeo")
        return Decimal(raw)

    @model_validator(mode="after")
    def whole_pieces(self):
        if self.unit == Unit.pza and self.quantity != self.quantity.to_integral_value():
            raise ValueError("Las piezas deben ser enteras")
        return self


class MovementCreate(MaterialMovementInput):
    kind: Literal[MovementKind.entrada, MovementKind.salida]


class MovementView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    adjustment_id: UUID | None
    correction_id: UUID | None
    supplier_return_id: UUID | None
    replacement_receipt_id: UUID | None
    production_plan_id: UUID | None
    material_id: UUID
    kind: MovementKind
    quantity: Decimal
    unit: Unit
    reference: str
    reason: str
    actor_id: UUID
    idempotency_key: UUID
    occurred_at: datetime
    balance_before: Decimal
    balance_after: Decimal
    stock_version: int


class BalanceView(BaseModel):
    material_id: UUID
    sku: str
    name: str
    unit: Unit
    is_active: bool
    quantity: Decimal
    version: int
    updated_at: datetime
