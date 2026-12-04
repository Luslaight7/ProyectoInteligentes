"""Consulta del corte de abastecimiento y configuración por material."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import audit, recheck_admin
from app.database import get_db
from app.materials.models import Material, Unit
from app.replenishment.forecasts import ForecastInput, ForecastReference, ForecastSource, publish
from app.replenishment.history import MaterialHistoryInput, MaterialHistoryView, publish_history
from app.replenishment.models import ReplenishmentSettings
from app.replenishment.schemas import DemandView, ProjectionView, RecommendationView, SettingsUpdate, SettingsValues, SettingsView
from app.replenishment.snapshot import read_snapshot, settings_for
from app.security import Identity, current_identity, require_admin

router = APIRouter(prefix="/replenishment", tags=["Abastecimiento"])
Db = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[Identity, Depends(current_identity)]
Admin = Annotated[Identity, Depends(require_admin)]
Horizon = Annotated[int, Query(ge=1, le=90)]
FIELDS = tuple(SettingsValues.model_fields)


def values(record):
    return SettingsValues(**({field: getattr(record, field) for field in FIELDS} if record else {}))


def settings_view(material_id, record):
    return SettingsView(material_id=material_id, effective_z=settings_for(record).z, **values(record).model_dump())


def snapshot_metadata(result, source):
    return {"as_of": result.as_of, "local_day": result.local_day, "overdue_plan_ids": result.overdue_plan_ids,
            "forecast_source": source, "forecast_sources": result.forecast_sources}


@router.get("/materials/{material_id}/settings", response_model=SettingsView)
def get_settings(material_id: UUID, identity: Authenticated, db: Db):
    if db.get(Material, material_id) is None:
        raise HTTPException(404, "Material no encontrado")
    return settings_view(material_id, db.get(ReplenishmentSettings, material_id))


@router.patch("/materials/{material_id}/settings", response_model=SettingsView)
def update_settings(material_id: UUID, data: SettingsUpdate, identity: Admin, db: Db, request: Request):
    recheck_admin(db, identity.user, lock=True)
    material = db.scalar(select(Material).where(Material.id == material_id).with_for_update())
    if material is None:
        raise HTTPException(404, "Material no encontrado")
    minimum = data.minimum_stock
    if material.unit == Unit.pza and minimum is not None and minimum != minimum.to_integral_value():
        raise HTTPException(422, "El mínimo de un material en piezas debe ser entero")
    record = db.get(ReplenishmentSettings, material_id)
    before = values(record).model_dump(mode="json")
    if record is None:
        record = ReplenishmentSettings(material_id=material_id)
    for field, value in data.model_dump(exclude_unset=True, exclude={"reason"}).items():
        setattr(record, field, value)
    after = values(record).model_dump(mode="json")
    if before != after:
        db.add(record)
        audit(db, identity.user, "replenishment.settings.updated", material_id, data.reason,
              request.state.request_id, before=before, after=after)
        db.commit()
    return settings_view(material_id, record)


@router.post("/forecasts", response_model=ForecastReference, status_code=201,
             responses={200: {"description": "Publicación ya registrada con los mismos datos"}})
def create_forecast(data: ForecastInput, identity: Admin, db: Db, request: Request, response: Response):
    recheck_admin(db, identity.user, lock=True)
    result, replayed = publish(db, identity.user, data, request.state.request_id)
    response.status_code = 200 if replayed else 201
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return result


@router.post("/materials/{material_id}/history", response_model=MaterialHistoryView, status_code=201,
             responses={200: {"description": "Publicación ya registrada con los mismos datos"}})
def create_material_history(material_id: UUID, data: MaterialHistoryInput, identity: Admin, db: Db,
                            request: Request, response: Response):
    recheck_admin(db, identity.user, lock=True)
    result, replayed = publish_history(db, identity.user, material_id, data, request.state.request_id)
    response.status_code = 200 if replayed else 201
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return result


@router.get("/demand", response_model=DemandView)
def get_demand(identity: Authenticated, db: Db, horizon: Horizon = 30,
               forecast_source: ForecastSource = "operational"):
    result = read_snapshot(db, horizon, forecast_source)
    return DemandView(days=result.demand, **snapshot_metadata(result, forecast_source))


@router.get("/projections/{material_id}", response_model=ProjectionView)
def get_projection(material_id: UUID, identity: Authenticated, db: Db, horizon: Horizon = 30,
                   forecast_source: ForecastSource = "operational"):
    result = read_snapshot(db, horizon, forecast_source)
    projection = next((row for row in result.projection.materials if row.material_id == str(material_id)), None)
    if projection is None:
        raise HTTPException(404, "Material no encontrado")
    excluded = tuple(row for row in result.projection.excluded_receipts if row.receipt.material_id == str(material_id))
    return ProjectionView(projection=projection, excluded_receipts=excluded, **snapshot_metadata(result, forecast_source))


@router.get("/recommendations", response_model=RecommendationView)
def get_recommendations(identity: Authenticated, db: Db, horizon: Horizon = 30, material_id: UUID | None = None,
                        forecast_source: ForecastSource = "operational"):
    result = read_snapshot(db, horizon, forecast_source)
    selected = result.recommendations
    if material_id is not None:
        selected = tuple(row for row in selected if row.material_id == str(material_id))
        if not selected:
            raise HTTPException(404, "Material no encontrado")
    return RecommendationView(recommendations=selected, **snapshot_metadata(result, forecast_source))
