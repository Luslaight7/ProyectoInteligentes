"""Contratos, publicación y selección de pronósticos con trazabilidad."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Date, cast, func, select, text

from app.accounts import audit
from app.ai.evaluation import BASELINES, METHODS
from app.ai.registry import ForecastDay
from app.materials.models import Material, Unit
from app.materials.schemas import Reason
from app.production.models import FinishedProduct
from app.replenishment.models import ForecastPublication
from app.schemas import InputModel

LOCAL_ZONE = "America/Mexico_City"
ForecastSource = Literal["operational", "simulation"]
Quality = Literal["validated_model", "previous_validated_model", "baseline", "simulated", "unavailable"]
Quantity = Annotated[Decimal, Field(ge=0, le=Decimal("999999999999.999"))]


class ForecastInput(InputModel):
    publication_id: UUID
    product_id: UUID | None = None
    material_id: UUID | None = None
    unit: Unit
    source: ForecastSource
    cutoff_on: date
    quantities: list[Quantity | None] = Field(min_length=1, max_length=90)
    quality: Quality
    method: str | None = Field(default=None, max_length=40)
    model_version: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    training_cutoff: date | None = None
    reason: Reason

    @model_validator(mode="after")
    def consistent_metadata(self):
        if (self.product_id is None) == (self.material_id is None):
            raise ValueError("Selecciona un producto o un material")
        if self.product_id is not None and self.unit != Unit.pza:
            raise ValueError("El pronóstico de producto debe expresarse en piezas")
        model_quality = self.quality in ("validated_model", "previous_validated_model")
        if model_quality:
            if (self.method not in METHODS or self.method in BASELINES or self.model_version is None
                    or self.training_cutoff is None or self.training_cutoff > self.cutoff_on):
                raise ValueError("El pronóstico de modelo requiere método, huella y corte de entrenamiento compatibles")
        elif self.model_version is not None or self.training_cutoff is not None:
            raise ValueError("La versión y el entrenamiento corresponden a pronósticos de modelo")
        if self.quality == "baseline" and self.method not in BASELINES:
            raise ValueError("Selecciona un método de referencia admitido")
        if self.quality == "simulated" and (self.source != "simulation" or self.method != "scenario"):
            raise ValueError("Un escenario manual debe publicarse como simulación")
        empty = all(quantity is None for quantity in self.quantities)
        if empty != (self.quality == "unavailable") or (empty and self.method is not None):
            raise ValueError("Un pronóstico no disponible lleva todas sus cantidades vacías y no lleva método")
        return self


class ForecastReference(BaseModel):
    publication_id: UUID
    product_id: UUID | None
    material_id: UUID | None
    source: ForecastSource
    cutoff_on: date
    published_at: datetime
    unit: Unit
    quality: Quality
    method: str | None
    model_version: str | None
    training_cutoff: date | None
    horizon: int


def publication_from_days(points: tuple[ForecastDay, ...], *, publication_id: UUID, item_id: UUID,
                          source: ForecastSource, reason: str) -> ForecastInput:
    """Traduce la salida del motor de IA a una publicación del catálogo local."""
    if not points:
        raise ValueError("Se requiere al menos un día de pronóstico")
    first = points[0]
    kind, _ = first.series_id.split("/", 1)
    if kind not in ("product", "direct"):
        raise ValueError("Tipo de serie incompatible")
    metadata = (first.series_id, first.unit, first.forecast_cutoff, first.method, first.model_version,
                first.training_cutoff, first.quality_status)
    for offset, point in enumerate(points):
        if (point.forecast_date != first.forecast_cutoff + timedelta(days=offset)
            or point.horizon_days != offset + 1
            or (point.series_id, point.unit, point.forecast_cutoff, point.method, point.model_version,
                point.training_cutoff, point.quality_status) != metadata):
            raise ValueError("Los días deben ser contiguos y pertenecer a la misma serie y versión")
    return ForecastInput(publication_id=publication_id, product_id=item_id if kind == "product" else None,
                         material_id=item_id if kind == "direct" else None, source=source, unit=first.unit,
                         cutoff_on=first.forecast_cutoff,
                         quantities=[None if point.predicted_qty is None else Decimal(str(point.predicted_qty))
                                     for point in points],
                         quality=first.quality_status, method=first.method, model_version=first.model_version,
                         training_cutoff=first.training_cutoff, reason=reason)


def reference(row: ForecastPublication) -> ForecastReference:
    data = row.payload
    return ForecastReference(publication_id=row.id, product_id=row.product_id, material_id=row.material_id,
                             source=row.source, cutoff_on=row.cutoff_on, published_at=row.published_at,
                             unit=data["unit"], quality=data["quality"], method=data["method"],
                             model_version=data["model_version"], training_cutoff=data["training_cutoff"],
                             horizon=len(data["quantities"]))


def lock_forecast_stream(db, *, item_id: UUID, source: ForecastSource, cutoff: date):
    scope = f"forecast-stream:{source}:{item_id}:{cutoff}".encode()
    key = int.from_bytes(sha256(scope).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})


def stage_publication(db, actor, data: ForecastInput, correlation: str, *,
                      operation: str = "replenishment.forecast.published") -> tuple[ForecastReference, bool]:
    payload = data.model_dump(mode="json")
    lock_key = int.from_bytes(sha256(b"replenishment-forecast:" + data.publication_id.bytes).digest()[:8],
                              "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    found = db.get(ForecastPublication, data.publication_id)
    if found is not None:
        if found.payload != payload or found.published_by != actor.id:
            raise HTTPException(409, "El identificador ya corresponde a otra publicación")
        return reference(found), True
    local_day = db.scalar(select(cast(func.timezone(LOCAL_ZONE, func.transaction_timestamp()), Date)))
    if data.cutoff_on > local_day:
        raise HTTPException(422, "El corte de publicación no puede estar en el futuro")
    if data.material_id:
        material = db.get(Material, data.material_id)
        if material is None:
            raise HTTPException(404, "Material no encontrado")
        if material.unit != data.unit:
            raise HTTPException(422, "La unidad del pronóstico no coincide con el material")
    elif db.get(FinishedProduct, data.product_id) is None:
        raise HTTPException(404, "Producto no encontrado")
    row = ForecastPublication(id=data.publication_id, product_id=data.product_id, material_id=data.material_id,
                              published_by=actor.id, source=data.source, cutoff_on=data.cutoff_on, payload=payload)
    db.add(row)
    db.flush()
    result = reference(row)
    audit(db, actor, operation, row.id, data.reason, correlation,
          after=result.model_dump(mode="json"))
    return result, False


def publish(db, actor, data: ForecastInput, correlation: str) -> tuple[ForecastReference, bool]:
    lock_forecast_stream(db, item_id=data.product_id or data.material_id, source=data.source, cutoff=data.cutoff_on)
    result, replayed = stage_publication(db, actor, data, correlation)
    if not replayed:
        db.commit()
    return result, replayed


def forecasts_at_cut(db, start, end, source, products, materials):
    # Una publicación reemplaza la serie anterior completa, incluso si tiene menos días o datos ausentes.
    query = select(ForecastPublication).where(ForecastPublication.source == source,
        ForecastPublication.cutoff_on <= start, ForecastPublication.cutoff_on >= start - timedelta(days=89))
    query = query.order_by(ForecastPublication.cutoff_on.desc(), ForecastPublication.published_at.desc(),
                           ForecastPublication.id.desc())
    seen, references = set(), []
    product_values, direct_values = {}, {}
    for row in db.scalars(query):
        code = str(row.product_id or row.material_id)
        kind = "product" if row.product_id is not None else "direct"
        if code not in (products if kind == "product" else materials) or (kind, code) in seen:
            continue
        seen.add((kind, code))
        ref = reference(row)
        if ref.cutoff_on + timedelta(days=ref.horizon - 1) < start:
            continue
        references.append(ref)
        quantities = product_values if kind == "product" else direct_values
        for offset, value in enumerate(row.payload["quantities"]):
            day = row.cutoff_on + timedelta(days=offset)
            if start <= day <= end:
                quantities[day, code] = None if value is None else Decimal(value)
    return product_values, direct_values, tuple(references)
