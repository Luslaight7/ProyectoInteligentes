"""Contratos: cantidades exactas reutilizadas; estados no editables por cliente."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, Field, StrictBool, StringConstraints, model_validator

from app.inventory.models import MAX_QUANTITY
from app.inventory.schemas import MovementCreate
from app.materials.models import Unit
from app.materials.schemas import MaterialName, Reason
from app.schemas import InputModel

Quantity = Annotated[Decimal, BeforeValidator(MovementCreate.exact_decimal), Field(gt=0, le=MAX_QUANTITY)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class SupplierCreate(InputModel):
    code: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,39}$", max_length=40)
    name: MaterialName


class SupplierUpdate(InputModel):
    name: MaterialName | None = None
    is_active: StrictBool | None = None
    reason: Reason

    @model_validator(mode="after")
    def changes(self):
        fields = self.model_fields_set - {"reason"}
        if not fields or any(getattr(self, f) is None for f in fields):
            raise ValueError("Indicar cambios no nulos")
        return self


class LineCreate(InputModel):
    material_id: UUID
    unit: Unit
    ordered_quantity: Quantity
    expected_on: date | None = None


class OrderCreate(InputModel):
    external_reference: Reference
    supplier_id: UUID
    ordered_on: date
    lines: list[LineCreate] = Field(min_length=1, max_length=100)
    reason: Reason

class ReasonInput(InputModel):
    reason: Reason


class LineAmendment(ReasonInput):
    ordered_quantity: Quantity | None = None
    expected_on: date | None = None

    @model_validator(mode="after")
    def changes(self):
        if not (self.model_fields_set - {"reason"}):
            raise ValueError("Indicar cantidad o fecha prevista")
        if "ordered_quantity" in self.model_fields_set and self.ordered_quantity is None:
            raise ValueError("La cantidad no puede ser null")
        return self


class Cancellation(ReasonInput):
    quantity: Quantity


class ReceiptCreate(ReasonInput):
    line_id: UUID
    quantity: Quantity
    unit: Unit
    reference: Reference


class SupplierView(BaseModel):
    id: UUID
    code: str
    name: str
    is_active: bool
    created_at: datetime


class LineView(BaseModel):
    id: UUID
    material_id: UUID
    unit: Unit
    ordered_quantity: Decimal
    received_quantity: Decimal
    cancelled_quantity: Decimal
    pending_quantity: Decimal
    expected_on: date | None
    is_overdue: bool
    reliable_expected_on: date | None
    status: str
    last_received_at: datetime | None
    completed_delivery_at: datetime | None


class OrderView(BaseModel):
    id: UUID
    external_reference: str
    supplier_id: UUID
    supplier_name: str
    ordered_on: date
    activated_at: datetime | None
    status: str
    is_overdue: bool
    lines: list[LineView]
    created_by: UUID
    created_at: datetime


class ReceiptView(BaseModel):
    id: UUID
    line_id: UUID
    quantity: Decimal
    unit: Unit
    reference: str
    reason: str
    actor_id: UUID
    idempotency_key: UUID
    movement_id: UUID
    received_at: datetime


class ReceiptResult(BaseModel):
    receipt: ReceiptView
    order: OrderView


class ReopeningView(BaseModel):
    id: UUID
    order_id: UUID
    opened_by: UUID
    reason: str
    opened_at: datetime
    closed_at: datetime | None


class CorrectionCreate(ReasonInput):
    corrected_quantity: Decimal = Field(ge=0, le=MAX_QUANTITY)

    @classmethod
    def model_validate_quantity(cls, value):
        return value

    @model_validator(mode="before")
    @classmethod
    def exact_quantity(cls, data):
        if isinstance(data, dict) and "corrected_quantity" in data:
            data = dict(data)
            raw = data["corrected_quantity"]
            if isinstance(raw, bool):
                raise ValueError("Enviar cantidad como texto decimal o entero")
            if raw == 0 or raw == "0":
                data["corrected_quantity"] = Decimal("0")
            else:
                data["corrected_quantity"] = MovementCreate.exact_decimal(raw)
        return data


class CorrectionView(BaseModel):
    id: UUID
    receipt_id: UUID
    reopening_id: UUID | None
    expected_quantity: Decimal
    corrected_quantity: Decimal
    unit: Unit
    requester_id: UUID
    reason: str
    status: Literal["Pendiente", "Aprobada", "Rechazada"]
    created_at: datetime
    reviewer_id: UUID | None
    review_reason: str | None
    reviewed_at: datetime | None
    movement_id: UUID | None


class ReturnCreate(ReasonInput):
    quantity: Quantity
    unit: Unit
    reference: Reference


class ReturnView(BaseModel):
    id: UUID
    receipt_id: UUID
    quantity: Decimal
    unit: Unit
    reference: str
    reason: str
    actor_id: UUID
    idempotency_key: UUID
    movement_id: UUID
    returned_at: datetime


class ReplacementCreate(ReasonInput):
    quantity: Quantity
    unit: Unit
    reference: Reference


class ReplacementView(BaseModel):
    id: UUID
    return_id: UUID
    quantity: Decimal
    received_quantity: Decimal
    pending_quantity: Decimal
    unit: Unit
    reference: str
    reason: str
    registered_by: UUID
    idempotency_key: UUID
    registered_at: datetime


class ReplacementReceiptCreate(ReasonInput):
    quantity: Quantity
    unit: Unit
    reference: Reference


class ReplacementReceiptView(BaseModel):
    id: UUID
    replacement_id: UUID
    quantity: Decimal
    unit: Unit
    reference: str
    reason: str
    actor_id: UUID
    idempotency_key: UUID
    movement_id: UUID
    received_at: datetime


class ReplacementReceiptResult(BaseModel):
    receipt: ReplacementReceiptView
    replacement: ReplacementView
