"""Seguimiento de recomendaciones y partidas ya registradas por Compras."""

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text

from app.accounts import audit
from app.materials.models import Material, Unit
from app.materials.schemas import Reason
from app.models import Role
from app.purchasing.models import PurchaseLine, PurchaseOrder
from app.replenishment.demand import ZERO
from app.replenishment.models import RecommendationCase, RecommendationEvent, RecommendationLink
from app.replenishment.recommendations import Recommendation
from app.replenishment.routes import Authenticated, Db
from app.replenishment.snapshot import calculate_snapshot, read_snapshot, snapshot_session
from app.schemas import InputModel

router = APIRouter(prefix="/replenishment/recommendation-cases", tags=["Seguimiento de abastecimiento"])
Key = Annotated[UUID, Header(alias="Idempotency-Key")]
ManualAction = Literal["postpone", "discard", "resume"]


class RevisionInput(InputModel):
    horizon: Annotated[int, Field(strict=True, ge=1, le=90)] = 30
    reason: Reason


class LinkInput(InputModel):
    line_id: UUID
    quantity: Decimal = Field(gt=0, le=Decimal("999999999999.999"), decimal_places=3)
    reason: Reason


class StatusInput(InputModel):
    action: ManualAction
    reason: Reason


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    case_id: UUID
    actor_id: UUID
    action: str
    request: dict
    result: dict
    occurred_at: datetime


class LinkView(BaseModel):
    line_id: UUID
    order_id: UUID
    external_reference: str
    linked_quantity: Decimal
    managed_quantity: Decimal
    received_quantity: Decimal


class CaseView(BaseModel):
    id: UUID
    material_id: UUID
    horizon: int
    as_of: datetime
    state: Literal["Pendiente", "Gestionada parcialmente", "Gestionada", "Pospuesta", "Descartada"]
    last_revision: EventView
    current: Recommendation
    managed_quantity: Decimal
    received_linked_quantity: Decimal
    remaining_recommended: Decimal | None
    links: tuple[LinkView, ...]


def by_case(db, case_id, *, lock=False):
    query = select(RecommendationCase).where(RecommendationCase.id == case_id)
    case = db.scalar(query.with_for_update() if lock else query)
    if case is None:
        raise HTTPException(404, "Recomendación registrada no encontrada")
    return case


def last_event(db, case_id, *actions):
    return db.scalar(select(RecommendationEvent).where(RecommendationEvent.case_id == case_id,
        RecommendationEvent.action.in_(actions)).order_by(
            RecommendationEvent.occurred_at.desc(), RecommendationEvent.id.desc()).limit(1))


def prepare_write(db, identity, key, action, payload):
    actor = identity.user
    db.refresh(actor, with_for_update={"read": True})
    if not actor.is_active or actor.role not in (Role.ADM, Role.COM):
        raise HTTPException(403, "Gestión reservada a Administración y Compras")
    lock_key = int.from_bytes(sha256(b"replenishment-case:" + key.bytes).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
    previous = db.get(RecommendationEvent, key)
    if previous is not None and (previous.actor_id, previous.action, previous.request) != (actor.id, action, payload):
        raise HTTPException(409, "La clave identifica otra operación")
    return actor, previous


def replay(response, event):
    response.status_code = 200
    response.headers["Idempotency-Replayed"] = "true"
    return event


def save_event(db, case, actor, key, action, payload, result, correlation, *, before=None):
    event = RecommendationEvent(id=key, case_id=case.id, actor_id=actor.id, action=action,
                                request=payload, result=result)
    db.add(event)
    db.flush()
    audit(db, actor, f"replenishment.case.{action}", case.id, payload["reason"], correlation,
          before=before, after={"event_id": str(event.id), **result})
    return event


def candidate(snapshot, material_id):
    return next(row for row in snapshot.recommendations if row.material_id == str(material_id))


@router.post("/materials/{material_id}/revisions", response_model=EventView, status_code=201)
def record_revision(material_id: UUID, data: RevisionInput, identity: Authenticated, db: Db, key: Key,
                    request: Request, response: Response):
    body = {"material_id": str(material_id), **data.model_dump(mode="json")}
    actor, previous = prepare_write(db, identity, key, "revision", body)
    if previous is not None:
        return replay(response, previous)
    material = db.scalar(select(Material).where(Material.id == material_id).with_for_update())
    if material is None:
        raise HTTPException(404, "Material no encontrado")
    if not material.is_active:
        raise HTTPException(409, "El material está inactivo")
    case = db.scalar(select(RecommendationCase).where(RecommendationCase.material_id == material_id,
                     RecommendationCase.horizon == data.horizon).with_for_update())
    snapshot = read_snapshot(db, data.horizon)
    recommendation = candidate(snapshot, material_id)
    if case is None:
        if recommendation.quantity is None or recommendation.quantity <= ZERO:
            raise HTTPException(409, "El corte no tiene una cantidad positiva para iniciar el seguimiento")
        case = RecommendationCase(material_id=material_id, horizon=data.horizon)
        db.add(case)
        db.flush()
    previous_revision = last_event(db, case.id, "revision")
    result = {
        "as_of": snapshot.as_of.isoformat(), "local_day": snapshot.local_day.isoformat(),
        "recommendation": jsonable_encoder(recommendation, custom_encoder={Decimal: str}),
        "forecast_publication_ids": [str(source.publication_id) for source in snapshot.forecast_sources],
    }
    event = save_event(db, case, actor, key, "revision", body, result, request.state.request_id,
                       before=previous_revision.result if previous_revision else None)
    db.commit()
    return event


@router.post("/{case_id}/links", response_model=EventView, status_code=201)
def link_order(case_id: UUID, data: LinkInput, identity: Authenticated, db: Db, key: Key,
               request: Request, response: Response):
    body = {"case_id": str(case_id), **data.model_dump(mode="json")}
    actor, previous = prepare_write(db, identity, key, "link", body)
    if previous is not None:
        return replay(response, previous)
    case = by_case(db, case_id, lock=True)
    found = db.execute(select(PurchaseLine, PurchaseOrder).join(
        PurchaseOrder, PurchaseLine.order_id == PurchaseOrder.id).where(PurchaseLine.id == data.line_id)
        .with_for_update(of=PurchaseLine)).one_or_none()
    if found is None:
        raise HTTPException(404, "Partida de compra no encontrada")
    line, order = found
    if (line.material_id != case.material_id or order.activated_at is None
            or data.quantity > line.ordered_quantity - line.cancelled_quantity):
        raise HTTPException(409, "La partida debe estar confirmada, ser del mismo material y tener cantidad vigente suficiente")
    if data.quantity.as_tuple().exponent < -3 or (line.unit == Unit.pza.value and
                                                   data.quantity != data.quantity.to_integral_value()):
        raise HTTPException(422, "Cantidad incompatible con la precisión de la unidad")
    if db.get(RecommendationLink, line.id) is not None:
        raise HTTPException(409, "La partida ya está vinculada a una recomendación")
    result = {"line_id": str(line.id), "order_id": str(order.id),
              "external_reference": order.external_reference, "quantity": str(data.quantity)}
    event = save_event(db, case, actor, key, "link", body, result, request.state.request_id)
    db.add(RecommendationLink(line_id=line.id, case_id=case.id, event_id=event.id, quantity=data.quantity))
    db.commit()
    return event


@router.post("/{case_id}/status", response_model=EventView, status_code=201)
def manage_status(case_id: UUID, data: StatusInput, identity: Authenticated, db: Db, key: Key,
                  request: Request, response: Response):
    body = {"case_id": str(case_id), **data.model_dump(mode="json")}
    actor, previous = prepare_write(db, identity, key, data.action, body)
    if previous is not None:
        return replay(response, previous)
    case = by_case(db, case_id, lock=True)
    prior = last_event(db, case_id, "postpone", "discard", "resume")
    result = {"manual_state": {"postpone": "Pospuesta", "discard": "Descartada", "resume": None}[data.action]}
    event = save_event(db, case, actor, key, data.action, body, result, request.state.request_id,
                       before=prior.result if prior else None)
    db.commit()
    return event


@router.get("/{case_id}", response_model=CaseView)
def get_case(case_id: UUID, identity: Authenticated, db: Db):
    with snapshot_session(db) as read:
        return case_view(read, case_id)


def case_view(db, case_id):
    case = by_case(db, case_id)
    revision = last_event(db, case_id, "revision")
    if revision is None:
        raise HTTPException(409, "La recomendación no tiene una revisión registrada")
    manual = last_event(db, case_id, "postpone", "discard", "resume")
    snapshot = calculate_snapshot(db, case.horizon)
    current = candidate(snapshot, case.material_id)
    links = []
    for link, line, order in db.execute(select(RecommendationLink, PurchaseLine, PurchaseOrder)
        .select_from(RecommendationLink)
        .join(PurchaseLine, PurchaseLine.id == RecommendationLink.line_id)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseLine.order_id)
        .where(RecommendationLink.case_id == case.id).order_by(RecommendationLink.line_id)):
        managed = min(link.quantity, line.ordered_quantity - line.cancelled_quantity)
        links.append(LinkView(line_id=line.id, order_id=order.id, external_reference=order.external_reference,
                              linked_quantity=link.quantity, managed_quantity=managed,
                              received_quantity=min(managed, line.received_quantity)))
    managed = sum((link.managed_quantity for link in links), ZERO)
    received = sum((link.received_quantity for link in links), ZERO)
    manual_state = manual.result["manual_state"] if manual is not None else None
    state = "Pendiente"
    if manual_state is not None:
        state = manual_state
    elif managed > ZERO:
        state = "Gestionada" if current.status == "no_need" else "Gestionada parcialmente"
    # La proyección ya incorporó stock físico y partidas pendientes a sus fechas.
    return CaseView(id=case.id, material_id=case.material_id, horizon=case.horizon, as_of=snapshot.as_of,
                    state=state, last_revision=revision, current=current, managed_quantity=managed,
                    received_linked_quantity=received, remaining_recommended=current.quantity, links=tuple(links))


@router.get("", response_model=list[UUID])
def list_cases(identity: Authenticated, db: Db, material_id: UUID | None = None,
               limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    query = select(RecommendationCase.id)
    if material_id is not None:
        query = query.where(RecommendationCase.material_id == material_id)
    return db.scalars(query.order_by(RecommendationCase.material_id, RecommendationCase.horizon)
                      .limit(limit).offset(offset)).all()


@router.get("/{case_id}/events", response_model=list[EventView])
def event_history(case_id: UUID, identity: Authenticated, db: Db,
                  limit: Annotated[int, Query(ge=1, le=100)] = 50, offset: Annotated[int, Query(ge=0)] = 0):
    by_case(db, case_id)
    return db.scalars(select(RecommendationEvent).where(RecommendationEvent.case_id == case_id)
        .order_by(RecommendationEvent.occurred_at.desc(), RecommendationEvent.id.desc())
        .limit(limit).offset(offset)).all()
