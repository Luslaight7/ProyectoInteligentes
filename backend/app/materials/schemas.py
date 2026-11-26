"""Contrato del catálogo: cambios explícitos y campos adicionales prohibidos."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from app.materials.models import Unit
from app.schemas import InputModel

MaterialName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class MaterialCreate(InputModel):
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{0,39}$", max_length=40,
                     description="Código único en mayúsculas, sin espacios; admite guion y guion bajo")
    name: MaterialName
    unit: Unit


class MaterialUpdate(InputModel):
    name: MaterialName | None = None
    is_active: StrictBool | None = None
    reason: Reason

    @model_validator(mode="after")
    def explicit_changes(self):
        changes = self.model_fields_set - {"reason"}
        if not changes or any(getattr(self, key) is None for key in changes):
            raise ValueError("Indicar nombre o estado activo, sin valores null")
        return self


class MaterialView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sku: str
    name: str
    unit: Unit
    is_active: bool
    created_at: datetime
    updated_at: datetime


class UnitView(BaseModel):
    code: Unit
    name: str
    decimal_places: int
