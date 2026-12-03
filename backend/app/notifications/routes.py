"""Bandeja privada de informes agrupados y avisos de riesgo."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import literal, select, union_all
from sqlalchemy.orm import Session

from app.database import get_db
from app.materials.models import Material, Unit
from app.models import Role
from app.notifications.devices import DeviceInput, DeviceView, register_device, revoke_device
from app.notifications.models import NotificationRun, ReportDelivery, RiskAlertDelivery, RiskIncident, RiskIncidentEvent
from app.replenishment.recommendations import Recommendation
from app.security import Identity, current_identity

router = APIRouter(prefix="/notifications", tags=["Notificaciones"])
Db = Annotated[Session, Depends(get_db)]
NotificationKind = Literal["risk", "report"]


class InboxItem(BaseModel):
    id: UUID
    kind: NotificationKind
    evaluated_at: datetime


class RiskAlertView(InboxItem):
    kind: Literal["risk"] = "risk"
    incident_id: UUID
    material_id: UUID
    sku: str
    unit: Unit
    action: Literal["open", "escalate"]
    first_shortage: date
    shortage_quantity: Decimal
    reasons: list[str]
    closed_at: datetime | None


class ActiveIncidentView(BaseModel):
    incident_id: UUID
    material_id: UUID


class ReportView(InboxItem):
    kind: Literal["report"] = "report"
    local_day: date
    recommendations: list[Recommendation]
    active_incidents: list[ActiveIncidentView]


def inbox_recipient(identity: Annotated[Identity, Depends(current_identity)]) -> UUID:
    if identity.user.role not in (Role.ADM, Role.COM):
        raise HTTPException(403, "Bandeja reservada a Administración y Compras")
    return identity.user.id


Recipient = Annotated[UUID, Depends(inbox_recipient)]
Authenticated = Annotated[Identity, Depends(current_identity)]


@router.put("/devices", response_model=DeviceView)
def put_android_device(data: DeviceInput, identity: Authenticated, db: Db, request: Request):
    return register_device(db, identity, data, request.state.request_id)


@router.delete("/devices/{device_id}", status_code=204)
def delete_android_device(device_id: UUID, identity: Authenticated, db: Db, request: Request):
    revoke_device(db, identity, device_id, request.state.request_id)
    return Response(status_code=204)


@router.get("", response_model=list[InboxItem])
def list_notifications(recipient: Recipient, db: Db, limit: Annotated[int, Query(ge=1, le=100)] = 25,
                       offset: Annotated[int, Query(ge=0)] = 0):
    risks = select(RiskIncidentEvent.id, literal("risk").label("kind"), RiskIncidentEvent.evaluated_at).join(
        RiskAlertDelivery, RiskAlertDelivery.event_id == RiskIncidentEvent.id
    ).where(RiskAlertDelivery.recipient_id == recipient)
    reports = select(NotificationRun.id, literal("report").label("kind"), NotificationRun.evaluated_at).join(
        ReportDelivery, ReportDelivery.run_id == NotificationRun.id
    ).where(ReportDelivery.recipient_id == recipient, NotificationRun.kind == "report")
    items = union_all(risks, reports).subquery()
    return db.execute(select(items).order_by(items.c.evaluated_at.desc(), items.c.kind, items.c.id)
                      .limit(limit).offset(offset)).mappings().all()


@router.get("/risk/{notice_id}", response_model=RiskAlertView)
def get_risk_notice(notice_id: UUID, recipient: Recipient, db: Db):
    result = db.execute(select(RiskIncidentEvent, RiskIncident, Material.sku, Material.unit)
                        .select_from(RiskAlertDelivery)
                        .join(RiskIncidentEvent, RiskAlertDelivery.event_id == RiskIncidentEvent.id)
                        .join(RiskIncident, RiskIncidentEvent.incident_id == RiskIncident.id)
                        .join(Material, RiskIncident.material_id == Material.id)
                        .where(RiskAlertDelivery.recipient_id == recipient,
                               RiskAlertDelivery.event_id == notice_id)).one_or_none()
    if result is None:
        raise HTTPException(404, "Aviso no encontrado")
    event, incident, sku, unit = result
    return RiskAlertView(id=event.id, evaluated_at=event.evaluated_at, incident_id=incident.id,
                         material_id=incident.material_id, sku=sku, unit=unit, action=event.action,
                         first_shortage=event.first_shortage, shortage_quantity=event.shortage_quantity,
                         reasons=event.reasons, closed_at=incident.closed_at)


@router.get("/report/{notice_id}", response_model=ReportView)
def get_report_notice(notice_id: UUID, recipient: Recipient, db: Db):
    run = db.scalar(select(NotificationRun).join(ReportDelivery, ReportDelivery.run_id == NotificationRun.id)
                    .where(ReportDelivery.recipient_id == recipient, NotificationRun.id == notice_id,
                           NotificationRun.kind == "report"))
    if run is None:
        raise HTTPException(404, "Aviso no encontrado")
    return ReportView(id=run.id, evaluated_at=run.evaluated_at, local_day=run.local_day, **run.payload)
