"""Solicitudes de cambios y revisiones independientes de planes en proceso."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.accounts import audit
from app.models import Role
from app.production.models import PlanChangeRequest, PlanOperation, PlanStatus
from app.production.plans import Key, get_plan, lock_plan_operation, plan_view, verify_plan_bom
from app.production.routes import Authenticated, Db, lock_actor
from app.production.schemas import PlanChangeCreate, PlanChangeReview, PlanChangeView, PlanChanges

router = APIRouter(prefix="/production-plans/{plan_id}/change-requests", tags=["Cambios de producción"])


def snapshot(row):
    return PlanChangeView.model_validate(row).model_dump(mode="json")


def response(result, status=200, *, replayed=False):
    return JSONResponse(result, status_code=status, headers={"Idempotency-Replayed": str(replayed).lower()})


def change_request(db, plan_id, change_id, *, lock=False):
    query = select(PlanChangeRequest).where(PlanChangeRequest.id == change_id, PlanChangeRequest.plan_id == plan_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Solicitud de cambio no encontrada")
    return row


@router.get("", response_model=list[PlanChangeView], summary="Consultar solicitudes de un plan")
def list_changes(plan_id: UUID, identity: Authenticated, db: Db,
                 status: Literal["Pendiente", "Aprobada", "Rechazada"] | None = None,
                 limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    get_plan(db, plan_id)
    query = select(PlanChangeRequest).where(PlanChangeRequest.plan_id == plan_id)
    if status is not None:
        query = query.where(PlanChangeRequest.status == status)
    return db.scalars(query.order_by(PlanChangeRequest.created_at.desc(), PlanChangeRequest.id)
                      .offset(offset).limit(limit)).all()


@router.get("/{change_id}", response_model=PlanChangeView, summary="Consultar una solicitud")
def read_change(plan_id: UUID, change_id: UUID, identity: Authenticated, db: Db):
    return change_request(db, plan_id, change_id)


@router.post("", response_model=PlanChangeView, status_code=201,
             summary="Solicitar modificar o cancelar un plan En proceso (ADM/PRO)")
def request_change(plan_id: UUID, data: PlanChangeCreate, identity: Authenticated, db: Db,
                   key: Key, request: Request):
    actor = lock_actor(db, identity, Role.ADM, Role.PRO)
    operation = "production_plans.change.request"
    payload = {"plan_id": str(plan_id), **data.model_dump(mode="json", exclude_unset=True)}
    previous = lock_plan_operation(db, actor, key, operation, payload)
    if previous is not None:
        return response(previous.result, replayed=True)
    plan = get_plan(db, plan_id, lock=True)
    if plan.status != PlanStatus.in_progress:
        raise HTTPException(409, "Solo se pueden solicitar cambios de planes En proceso")
    proposed = {}
    if data.changes is not None:
        verify_plan_bom(db, plan, data.changes.bom_version_id)
        changes = data.changes.model_dump(exclude_unset=True)
        if all(getattr(plan, field) == value for field, value in changes.items()):
            raise HTTPException(422, "La propuesta coincide con el plan actual")
        proposed = data.changes.model_dump(mode="json", exclude_unset=True)
    row = PlanChangeRequest(plan_id=plan.id, action=data.action, expected_revision=plan.revision,
                            proposed=proposed, reason=data.reason, requester_id=actor.id)
    db.add(row)
    db.flush()
    result = snapshot(row)
    audit(db, actor, operation, row.id, data.reason, request.state.request_id, after=result)
    db.add(PlanOperation(key=key, actor_id=actor.id, operation=operation, request=payload, result=result))
    db.commit()
    return response(result, 201)


@router.post("/{change_id}/{decision}", response_model=PlanChangeView,
             summary="Aprobar o rechazar una solicitud (administrador distinto)")
def review_change(plan_id: UUID, change_id: UUID, decision: Literal["approve", "reject"],
                  data: PlanChangeReview, identity: Authenticated, db: Db, key: Key, request: Request):
    actor = lock_actor(db, identity, Role.ADM)
    operation = f"production_plans.change.{decision}"
    payload = {"plan_id": str(plan_id), "change_id": str(change_id), "reason": data.reason}
    previous = lock_plan_operation(db, actor, key, operation, payload)
    if previous is not None:
        return response(previous.result, 409 if "detail" in previous.result else 200, replayed=True)
    plan = get_plan(db, plan_id, lock=True)
    row = change_request(db, plan_id, change_id, lock=True)
    if row.requester_id == actor.id:
        raise HTTPException(403, "Otra persona administradora debe resolver la solicitud")
    if row.status != "Pendiente":
        raise HTTPException(409, "La solicitud ya fue resuelta")
    before = snapshot(row)
    code = 200
    correlation = request.state.request_id
    if decision == "approve" and (plan.status != PlanStatus.in_progress or plan.revision != row.expected_revision):
        # Conservar la evidencia del conflicto sin modificar el plan o la solicitud.
        result = {"detail": "El plan cambió desde la solicitud. Revisa el estado y presenta una solicitud nueva.",
                  "id": str(row.id), "status": row.status}
        audit(db, actor, "production_plans.change.conflict", row.id, data.reason, correlation,
              before=before, after=result | {"plan_revision": plan.revision, "plan_status": plan.status.value})
        code = 409
    else:
        if decision == "approve":
            plan_before = plan_view(db, plan).model_dump(mode="json")
            if row.action == "cancel":
                plan.status = PlanStatus.cancelled
            else:
                changes = PlanChanges.model_validate(row.proposed)
                verify_plan_bom(db, plan, changes.bom_version_id)
                for field, value in changes.model_dump(exclude_unset=True).items():
                    setattr(plan, field, value)
            plan_after = plan_view(db, plan).model_dump(mode="json") | {"change_request_id": str(row.id)}
            audit(db, actor, "production_plans.change.apply", plan.id, data.reason, correlation,
                  before=plan_before, after=plan_after)
        row.status = "Aprobada" if decision == "approve" else "Rechazada"
        row.reviewer_id, row.review_reason, row.reviewed_at = actor.id, data.reason, datetime.now(UTC)
        result = snapshot(row)
        audit(db, actor, operation, row.id, data.reason, correlation, before=before, after=result)
    db.add(PlanOperation(key=key, actor_id=actor.id, operation=operation, request=payload, result=result))
    db.commit()
    return response(result, code)
