"""Consulta de existencias y movimientos ordinarios, sin ajustes ni recepciones de pedidos."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.inventory.models import MovementKind, StockBalance, StockMovement
from app.inventory.schemas import BalanceView, MovementCreate, MovementView
from app.inventory.service import record_movement
from app.materials.models import Material
from app.models import Role
from app.security import Identity, current_identity

router = APIRouter(prefix="/inventory", tags=["Inventario"])
Db = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[Identity, Depends(current_identity)]


def require_stock_writer(identity: Authenticated) -> Identity:
    if identity.user.role not in (Role.ADM, Role.ALM):
        raise HTTPException(status_code=403, detail="Operación reservada a Administración y Almacén")
    return identity


def balance_query():
    return select(StockBalance.material_id, Material.sku, Material.name, Material.unit,
                  Material.is_active, StockBalance.quantity, StockBalance.version,
                  StockBalance.updated_at).join(Material, StockBalance.material_id == Material.id)


@router.get("/balances", response_model=list[BalanceView], summary="Consultar existencias de materiales")
def list_balances(identity: Authenticated, db: Db, limit: int = Query(50, ge=1, le=100),
                  offset: int = Query(0, ge=0), is_active: bool | None = None):
    query = balance_query()
    if is_active is not None:
        query = query.where(Material.is_active == is_active)
    return db.execute(query.order_by(Material.sku).limit(limit).offset(offset)).mappings().all()


@router.get("/balances/{material_id}", response_model=BalanceView, summary="Consultar existencias de un material")
def get_balance(material_id: UUID, identity: Authenticated, db: Db):
    row = db.execute(balance_query().where(Material.id == material_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Existencias de material no encontradas")
    return row


@router.get("/movements", response_model=list[MovementView], summary="Consultar historial de movimientos")
def list_movements(identity: Authenticated, db: Db, material_id: UUID | None = None,
                   kind: MovementKind | None = None, production_plan_id: UUID | None = None,
                   limit: int = Query(50, ge=1, le=100),
                   offset: int = Query(0, ge=0)):
    query = select(StockMovement)
    if material_id is not None:
        query = query.where(StockMovement.material_id == material_id)
    if kind is not None:
        query = query.where(StockMovement.kind == kind)
    if production_plan_id is not None:
        query = query.where(StockMovement.production_plan_id == production_plan_id)
    return db.scalars(query.order_by(StockMovement.occurred_at.desc(), StockMovement.id)
                       .limit(limit).offset(offset)).all()


@router.get("/movements/{movement_id}", response_model=MovementView, summary="Consultar un movimiento")
def get_movement(movement_id: UUID, identity: Authenticated, db: Db):
    movement = db.get(StockMovement, movement_id)
    if movement is None:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")
    return movement


@router.post("/movements", response_model=MovementView, status_code=201,
             responses={200: {"description": "Reintento: movimiento original, sin repetir efectos"}},
             summary="Registrar entrada o salida (Administrador/Almacén)")
def create_movement(data: MovementCreate, identity: Annotated[Identity, Depends(require_stock_writer)],
                    request: Request, response: Response, db: Db,
                    idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key",
                        description="UUID nuevo para cada operación; conservarlo al reintentar la misma")]):
    movement, replayed = record_movement(db, identity.user, data, idempotency_key, request.state.request_id)
    response.status_code = 200 if replayed else 201
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return movement
