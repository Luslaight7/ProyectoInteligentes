from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.inventory.models import MAX_QUANTITY
from app.inventory.schemas import MovementCreate
from app.materials.models import Unit
from app.materials.schemas import Reason
from app.schemas import InputModel


class AdjustmentCreate(InputModel):
    material_id: UUID
    counted_quantity: Decimal = Field(ge=0, le=MAX_QUANTITY)
    observed_version: int = Field(ge=0, strict=True, description="Versión consultada antes del conteo; no sustituir por una posterior")
    unit: Unit
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    reason: Reason

    @field_validator("counted_quantity", mode="before")
    @classmethod
    def exact(cls, value):
        return MovementCreate.exact_decimal(value)

    @model_validator(mode="after")
    def whole(self):
        if self.unit == Unit.pza and self.counted_quantity != self.counted_quantity.to_integral_value():
            raise ValueError("Las piezas deben ser enteras")
        return self


class Review(InputModel):
    reason: Reason


class AdjustmentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    material_id: UUID
    counted_quantity: Decimal
    expected_quantity: Decimal
    observed_version: int
    unit: Unit
    reference: str
    reason: str
    requester_id: UUID
    status: Literal["Pendiente", "Aprobada", "Rechazada"]
    created_at: datetime
    reviewer_id: UUID | None
    review_reason: str | None
    reviewed_at: datetime | None
    movement_id: UUID | None
