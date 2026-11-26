"""Planes que conservan su receta y calculan necesidades teóricas."""

from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import func, select, text

from app.accounts import audit
from app.inventory.models import MovementKind, StockMovement
from app.inventory.routes import require_stock_writer
from app.inventory.schemas import MaterialMovementInput, MovementCreate, MovementView
from app.inventory.service import record_movement
from app.models import Role
from app.production.models import BomVersion, FinishedProduct, PlanOperation, PlanStatus, ProductionPlan
from app.production.routes import Authenticated, Db, lock_actor
from app.production.schemas import PlanCreate, PlanRequirement, PlanTransition, PlanUpdate, PlanView
from app.security import Identity

router = APIRouter(prefix="/production-plans", tags=["Planes de producción"])
Key = Annotated[UUID, Header(alias="Idempotency-Key", description="Conservar el UUID al reintentar la operación")]
StockWriter = Annotated[Identity, Depends(require_stock_writer)]


def plan_view(db, plan):
    bom = db.get(BomVersion, plan.bom_version_id)
    consumed = {(material_id, unit): quantity for material_id, unit, quantity in db.execute(
        select(StockMovement.material_id, StockMovement.unit, func.sum(StockMovement.quantity))
        .where(StockMovement.production_plan_id == plan.id)
        .group_by(StockMovement.material_id, StockMovement.unit)
    )}
    requirements = [
        PlanRequirement(material_id=line.material_id, unit=line.unit,
                        quantity_per_product=line.quantity,
                        required_quantity=line.quantity * plan.quantity,
                        consumed_quantity=consumed.pop((line.material_id, line.unit), Decimal(0)))
        for line in bom.lines
    ]
    # Conservar consumos históricos si otra BOM deja fuera un material.
    for (material_id, unit), quantity in sorted(consumed.items()):
        requirements.append(PlanRequirement(material_id=material_id, unit=unit,
                                            quantity_per_product=Decimal(0), required_quantity=Decimal(0),
                                            consumed_quantity=quantity))
    return PlanView(
        id=plan.id, product_id=plan.product_id, bom_version_id=bom.id,
        bom_version_number=bom.version_number, quantity=plan.quantity, planned_on=plan.planned_on,
        status=plan.status, created_by=plan.created_by, created_at=plan.created_at,
        requirements=requirements,
    )


def get_plan(db, plan_id, *, lock=False):
    query = select(ProductionPlan).where(ProductionPlan.id == plan_id)
    plan = db.scalar(query.with_for_update() if lock else query)
    if plan is None:
        raise HTTPException(404, "Plan de producción no encontrado")
    return plan


def verify_plan_bom(db, plan, bom_version_id):
    if bom_version_id is not None:
        bom = db.get(BomVersion, bom_version_id)
        if bom is None or bom.product_id != plan.product_id or bom.sealed_at is None:
            raise HTTPException(409, "Selecciona una BOM sellada del mismo producto")


def lock_plan_operation(db, actor, key, operation, payload):
    lock_key = int.from_bytes(sha256(b"production-plan:" + key.bytes).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    previous = db.get(PlanOperation, key)
    if previous is not None:
        if (previous.actor_id, previous.operation, previous.request) != (actor.id, operation, payload):
            raise HTTPException(409, "La clave de idempotencia ya identifica otra operación")
    return previous


def mutate(db, identity, key, operation, data, request, response, action, *, plan_id=None):
    actor = lock_actor(db, identity, Role.ADM, Role.PRO)
    payload = {"plan_id": str(plan_id) if plan_id else None, "data": data.model_dump(mode="json", exclude_unset=True)}
    previous = lock_plan_operation(db, actor, key, operation, payload)
    if previous is not None:
        response.status_code = 200
        response.headers["Idempotency-Replayed"] = "true"
        return previous.result
    plan, before = action(actor)
    db.flush()
    result = plan_view(db, plan).model_dump(mode="json")
    db.add(PlanOperation(key=key, actor_id=actor.id, operation=operation, request=payload, result=result))
    if before != result:
        audit(db, actor, operation, plan.id, data.reason, request.state.request_id,
              before=before, after=result)
    db.commit()
    response.headers["Idempotency-Replayed"] = "false"
    return result


@router.get("", response_model=list[PlanView], summary="Consultar planes de producción")
def list_plans(identity: Authenticated, db: Db, product_id: UUID | None = None,
               status: PlanStatus | None = None, limit: int = Query(50, ge=1, le=100),
               offset: int = Query(0, ge=0)):
    query = select(ProductionPlan)
    if product_id is not None:
        query = query.where(ProductionPlan.product_id == product_id)
    if status is not None:
        query = query.where(ProductionPlan.status == status)
    plans = db.scalars(query.order_by(ProductionPlan.planned_on, ProductionPlan.id).offset(offset).limit(limit))
    return [plan_view(db, plan) for plan in plans]


@router.get("/{plan_id}", response_model=PlanView, summary="Consultar plan y materiales requeridos")
def read_plan(plan_id: UUID, identity: Authenticated, db: Db):
    return plan_view(db, get_plan(db, plan_id))


@router.post("", response_model=PlanView, status_code=201, summary="Crear plan con la BOM vigente (ADM/PRO)")
def create_plan(data: PlanCreate, identity: Authenticated, db: Db, key: Key,
                request: Request, response: Response):
    def create(actor):
        # Comparte el bloqueo del producto con la activación de BOM.
        product = db.scalar(select(FinishedProduct).where(FinishedProduct.id == data.product_id).with_for_update())
        if product is None:
            raise HTTPException(404, "Producto no encontrado")
        if not product.is_active:
            raise HTTPException(409, "El producto está inactivo")
        bom_id = db.scalar(select(BomVersion.id).where(
            BomVersion.product_id == product.id, BomVersion.is_active.is_(True), BomVersion.sealed_at.is_not(None)))
        if bom_id is None:
            raise HTTPException(409, "El producto necesita una BOM vigente")
        plan = ProductionPlan(product_id=product.id, bom_version_id=bom_id, quantity=data.quantity,
                              planned_on=data.planned_on, created_by=actor.id)
        db.add(plan)
        return plan, None

    return mutate(db, identity, key, "production_plans.create", data, request, response, create)


@router.patch("/{plan_id}", response_model=PlanView, summary="Editar plan Planificado (ADM/PRO)")
def edit_plan(plan_id: UUID, data: PlanUpdate, identity: Authenticated, db: Db, key: Key,
              request: Request, response: Response):
    def edit(_actor):
        plan = get_plan(db, plan_id, lock=True)
        if plan.status != PlanStatus.planned:
            raise HTTPException(409, "Solo se puede editar directamente un plan Planificado")
        before = plan_view(db, plan).model_dump(mode="json")
        changes = data.model_dump(exclude_unset=True, exclude={"reason"})
        verify_plan_bom(db, plan, data.bom_version_id)
        for field, value in changes.items():
            setattr(plan, field, value)
        return plan, before

    return mutate(db, identity, key, "production_plans.update", data, request, response, edit, plan_id=plan_id)


TRANSITIONS = {
    "start": (PlanStatus.planned, PlanStatus.in_progress),
    "complete": (PlanStatus.in_progress, PlanStatus.completed),
    "cancel": (PlanStatus.planned, PlanStatus.cancelled),
}


@router.post("/{plan_id}/transitions/{action_name}", response_model=PlanView,
             summary="Cambiar estado del plan (ADM/PRO)",
             description="start: Planificado → En proceso. complete: En proceso → Completado. cancel: Planificado → Cancelado.")
def transition_plan(plan_id: UUID, action_name: Literal["start", "complete", "cancel"], data: PlanTransition,
                    identity: Authenticated, db: Db, key: Key, request: Request, response: Response):
    def transition(_actor):
        plan = get_plan(db, plan_id, lock=True)
        expected, following = TRANSITIONS[action_name]
        if plan.status != expected:
            if action_name == "cancel" and plan.status == PlanStatus.in_progress:
                raise HTTPException(409, "Cancelar un plan En proceso requiere aprobación administrativa")
            raise HTTPException(409, "La transición no corresponde al estado actual del plan")
        before = plan_view(db, plan).model_dump(mode="json")
        plan.status = following
        return plan, before

    return mutate(db, identity, key, f"production_plans.{action_name}", data, request, response,
                  transition, plan_id=plan_id)


@router.post("/{plan_id}/consumptions", response_model=MovementView, status_code=201,
             responses={200: {"description": "Reintento de una salida ya registrada"}},
             summary="Registrar salida física vinculada al plan (ADM/ALM)")
def consume_material(plan_id: UUID, data: MaterialMovementInput, identity: StockWriter, db: Db, key: Key,
                     request: Request, response: Response):
    movement, replayed = record_movement(db, identity.user,
        MovementCreate(**data.model_dump(), kind=MovementKind.salida),
        key, request.state.request_id, production_plan_id=plan_id)
    response.status_code = 200 if replayed else 201
    response.headers["Idempotency-Replayed"] = str(replayed).lower()
    return movement
