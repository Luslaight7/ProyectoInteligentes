from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.adjustments.models import Adjustment
from app.adjustments.schemas import AdjustmentCreate, AdjustmentView, Review
from app.adjustments.service import mutate
from app.inventory.routes import Authenticated, Db

router = APIRouter(prefix="/inventory/adjustments", tags=["Ajustes de inventario"])
Key = Annotated[UUID, Header(alias="Idempotency-Key", description="UUID nuevo por operación; conservar en reintentos")]


@router.get("", response_model=list[AdjustmentView])
def list_adjustments(identity: Authenticated, db: Db, material_id: UUID | None = None,
                     status: Literal["Pendiente", "Aprobada", "Rechazada"] | None = None,
                     limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    query = select(Adjustment)
    if material_id:
        query = query.where(Adjustment.material_id == material_id)
    if status:
        query = query.where(Adjustment.status == status)
    return db.scalars(query.order_by(Adjustment.created_at.desc(), Adjustment.id).limit(limit).offset(offset)).all()


@router.get("/{adjustment_id}", response_model=AdjustmentView)
def get_adjustment(adjustment_id: UUID, identity: Authenticated, db: Db):
    row = db.get(Adjustment, adjustment_id)
    if row is None:
        raise HTTPException(404, "Solicitud no encontrada")
    return row


def respond(result):
    body, code, replayed = result
    return JSONResponse(content=body, status_code=code, headers={"Idempotency-Replayed": str(replayed).lower()})


@router.post("", status_code=201, response_model=AdjustmentView,
             responses={200: {"description": "Reintento sin nueva solicitud"}}, summary="Solicitar ajuste por conteo (ADM/ALM)")
def create(data: AdjustmentCreate, identity: Authenticated, db: Db, request: Request, idempotency_key: Key):
    return respond(mutate(db, identity.user, "create", data, idempotency_key, request.state.request_id))


@router.post("/{adjustment_id}/approve", response_model=AdjustmentView, summary="Aprobar ajuste (otro ADM)")
def approve(adjustment_id: UUID, data: Review, identity: Authenticated, db: Db, request: Request, idempotency_key: Key):
    return respond(mutate(db, identity.user, "approve", data, idempotency_key, request.state.request_id, adjustment_id))


@router.post("/{adjustment_id}/reject", response_model=AdjustmentView, summary="Rechazar ajuste (otro ADM)")
def reject(adjustment_id: UUID, data: Review, identity: Authenticated, db: Db, request: Request, idempotency_key: Key):
    return respond(mutate(db, identity.user, "reject", data, idempotency_key, request.state.request_id, adjustment_id))
