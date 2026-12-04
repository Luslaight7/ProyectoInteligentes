"""Historial operativo de demanda total de materiales y evaluación temporal."""

from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import Date, cast, func, select, text
from sqlalchemy.orm import Session

from app.accounts import audit
from app.materials.models import Material, Unit
from app.materials.schemas import Reason
from app.replenishment.demand import ZERO
from app.replenishment.forecasts import LOCAL_ZONE, Quantity
from app.replenishment.models import MaterialHistoryPublication
from app.replenishment.policy import MaterialError, MonthlyUsage, last_complete_months
from app.schemas import InputModel

EvidenceReference = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=160)]
ActualQuantity = Annotated[Quantity, Field(decimal_places=3)]


class TemporalEstimate(InputModel):
    projected_material_total: Quantity
    issued_on: date
    trained_through: date


class DailyMaterialHistory(InputModel):
    quality: Literal["observed", "missing", "censored"]
    actual_material_total: ActualQuantity | None = None
    estimate: TemporalEstimate | None = None

    @model_validator(mode="after")
    def validate_observation(self):
        if (self.quality == "observed") != (self.actual_material_total is not None):
            raise ValueError("Solo un día observado lleva un total real, incluso si es cero")
        if self.estimate is not None and self.quality != "observed":
            raise ValueError("La evaluación requiere demanda total observada")
        return self


class MaterialHistoryInput(InputModel):
    publication_id: UUID
    unit: Unit
    month: date
    evidence_reference: EvidenceReference
    evaluation_reference: EvidenceReference | None = None
    days: list[DailyMaterialHistory] = Field(min_length=28, max_length=31, description="Un registro por día natural, en orden desde el día 1")
    reason: Reason

    @model_validator(mode="after")
    def validate_month(self):
        month = self.month
        if month.day != 1 or len(self.days) != monthrange(month.year, month.month)[1]:
            raise ValueError("Identifica el mes por su primer día e incluye todos sus días en orden")
        has_estimates = any(day.estimate is not None for day in self.days)
        if has_estimates != (self.evaluation_reference is not None):
            raise ValueError("Los pronósticos evaluados requieren una referencia de evaluación temporal")
        for offset, row in enumerate(self.days):
            if (self.unit == Unit.pza and row.actual_material_total is not None
                    and row.actual_material_total != row.actual_material_total.to_integral_value()):
                raise ValueError("La cantidad observada en piezas debe ser entera")
            estimate = row.estimate
            if estimate is not None and not (
                estimate.trained_through < estimate.issued_on <= month + timedelta(days=offset)
            ):
                raise ValueError("El entrenamiento debe preceder a la emisión y la emisión al cierre del día evaluado")
        return self


class MaterialHistoryView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    material_id: UUID
    month: date
    published_at: datetime


def publish_history(db: Session, actor, material_id: UUID, data: MaterialHistoryInput,
                    correlation: str) -> tuple[MaterialHistoryView, bool]:
    payload = data.model_dump(mode="json")
    lock = int.from_bytes(sha256(b"replenishment-history:" + data.publication_id.bytes).digest()[:8],
                          "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})
    previous = db.get(MaterialHistoryPublication, data.publication_id)
    if previous is not None:
        if (previous.material_id, previous.published_by, previous.payload) != (material_id, actor.id, payload):
            raise HTTPException(409, "El identificador ya corresponde a otra publicación")
        return MaterialHistoryView.model_validate(previous), True
    material = db.scalar(select(Material).where(Material.id == material_id).with_for_update())
    if material is None:
        raise HTTPException(404, "Material no encontrado")
    if material.unit != data.unit:
        raise HTTPException(422, "La unidad del historial no coincide con el material")
    today = db.scalar(select(cast(func.timezone(LOCAL_ZONE, func.clock_timestamp()), Date)))
    if data.month >= today.replace(day=1):
        raise HTTPException(422, "Solo se admite historial de meses cerrados")
    latest = db.scalar(select(MaterialHistoryPublication).where(
        MaterialHistoryPublication.material_id == material_id,
        MaterialHistoryPublication.month == data.month).order_by(
            MaterialHistoryPublication.published_at.desc(), MaterialHistoryPublication.id.desc()).limit(1))
    row = MaterialHistoryPublication(id=data.publication_id, material_id=material_id,
                                     month=data.month, payload=payload, published_by=actor.id)
    db.add(row)
    db.flush()
    result = MaterialHistoryView.model_validate(row)
    audit(db, actor, "replenishment.history.published", row.id, data.reason, correlation,
          before=MaterialHistoryView.model_validate(latest).model_dump(mode="json") if latest is not None else None,
          after=result.model_dump(mode="json") | {"evidence_reference": data.evidence_reference,
                                                  "evaluation_reference": data.evaluation_reference})
    db.commit()
    return result, False


def history_at_cut(db: Session, cutoff: date):
    history = MaterialHistoryPublication
    # PostgreSQL DISTINCT ON conserva una única versión por material y mes.
    query = select(history).where(history.month.in_(last_complete_months(cutoff))).distinct(
        history.month, history.material_id).order_by(
            history.month, history.material_id, history.published_at.desc(), history.id.desc())
    monthly, errors = defaultdict(list), defaultdict(list)
    for row in db.scalars(query):
        material_id = str(row.material_id)
        quantity = ZERO
        complete = True
        for offset, sample in enumerate(row.payload["days"]):
            if sample["quality"] != "observed":
                complete = False
                continue
            actual = Decimal(sample["actual_material_total"])
            quantity += actual
            estimate = sample["estimate"]
            if estimate is not None:
                errors[material_id].append(MaterialError(
                    material_id, row.payload["unit"], row.month + timedelta(days=offset),
                    date.fromisoformat(estimate["issued_on"]), date.fromisoformat(estimate["trained_through"]),
                    Decimal(estimate["projected_material_total"]), actual))
        monthly[material_id].append(MonthlyUsage(row.month, quantity if complete else None, complete))
    return monthly, errors
