"""Configuración editable y contratos de lectura de abastecimiento."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.materials.schemas import Reason
from app.replenishment.demand import DemandDay
from app.replenishment.forecasts import ForecastReference, ForecastSource
from app.replenishment.projection import ExcludedReceipt, MaterialProjection
from app.replenishment.recommendations import Recommendation
from app.schemas import InputModel

Days = Annotated[int, Field(strict=True, ge=0, le=3650)]


class SettingsValues(BaseModel):
    coverage_days: int | None = None
    manual_lead_days: int | None = None
    minimum_stock: Decimal | None = None
    z: Decimal | None = None


class SettingsView(SettingsValues):
    material_id: UUID
    effective_z: Decimal


class SettingsUpdate(InputModel):
    coverage_days: Days | None = None
    manual_lead_days: Days | None = None
    minimum_stock: Decimal | None = Field(default=None, ge=0, le=Decimal("999999999999.999"))
    z: Decimal | None = Field(default=None, gt=0, le=Decimal("99.999"))
    reason: Reason

    @field_validator("minimum_stock", "z", mode="before")
    @classmethod
    def exact_decimal_input(cls, value):
        if value is not None and (isinstance(value, bool) or not isinstance(value, (str, int, Decimal))):
            raise ValueError("Usa texto decimal o un entero")
        return value

    @field_validator("minimum_stock", "z")
    @classmethod
    def precision(cls, value):
        if value is not None and value.as_tuple().exponent < -3:
            raise ValueError("Se admiten hasta tres decimales")
        return value

    @model_validator(mode="after")
    def changed_fields(self):
        if self.model_fields_set == {"reason"}:
            raise ValueError("Indica al menos un parámetro a cambiar")
        return self


class SnapshotView(BaseModel):
    as_of: datetime
    local_day: date
    forecast_source: ForecastSource
    forecast_sources: tuple[ForecastReference, ...]
    overdue_plan_ids: tuple[str, ...]


class ProjectionView(SnapshotView):
    projection: MaterialProjection
    excluded_receipts: tuple[ExcludedReceipt, ...]


class DemandView(SnapshotView):
    days: tuple[DemandDay, ...]


class RecommendationView(SnapshotView):
    recommendations: tuple[Recommendation, ...]
