"""Bandeja privada de informes agrupados y avisos de riesgo."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import Integer, cast, func, literal, null, select, union_all
from sqlalchemy.orm import Session

from app.database import get_db
from app.materials.models import Material, Unit
from app.models import Role
from app.notifications.devices import DeviceInput, DeviceView, register_device, revoke_device
from app.notifications.models import NotificationRun, ReportDelivery, RiskAlertDelivery, RiskAlertGroupMember, RiskIncident, RiskIncidentEvent
from app.replenishment.recommendations import Recommendation
from app.replenishment.snapshot import read_snapshot
from app.security import Identity, current_identity

router = APIRouter(prefix="/notifications", tags=["Notificaciones"])
Db = Annotated[Session, Depends(get_db)]
NotificationKind = Literal["risk", "risk_group", "report"]


class InboxItem(BaseModel):
    id: UUID
    kind: NotificationKind
    evaluated_at: datetime
    material_count: int | None = None


class RiskAlertView(InboxItem):
    kind: Literal["risk"] = "risk"
    incident_id: UUID
    material_id: UUID
    sku: str
    name: str
    unit: Unit
    action: Literal["open", "escalate"]
    first_shortage: date
    shortage_quantity: Decimal
    reasons: list[str]
    closed_at: datetime | None


class RiskGroupView(InboxItem):
    kind: Literal["risk_group"] = "risk_group"
    local_day: date
    alerts: list[RiskAlertView]
    recommendations: list[Recommendation]


class ActiveIncidentView(BaseModel):
    incident_id: UUID
    material_id: UUID


class ReportMaterial(BaseModel):
    sku: str
    name: str


class ReportView(InboxItem):
    kind: Literal["report"] = "report"
    local_day: date
    recommendations: list[Recommendation]
    active_incidents: list[ActiveIncidentView]
    materials: dict[str, ReportMaterial]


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


@router.get("", response_model=list[InboxItem], response_model_exclude_none=True)
def list_notifications(recipient: Recipient, db: Db, limit: Annotated[int, Query(ge=1, le=100)] = 25,
                       offset: Annotated[int, Query(ge=0)] = 0):
    empty_count = cast(null(), Integer).label("material_count")
    risks = (select(RiskIncidentEvent.id, literal("risk").label("kind"), RiskIncidentEvent.evaluated_at, empty_count)
        .join(RiskAlertDelivery, RiskAlertDelivery.event_id == RiskIncidentEvent.id)
        .outerjoin(RiskAlertGroupMember, RiskAlertGroupMember.event_id == RiskIncidentEvent.id)
        .where(RiskAlertDelivery.recipient_id == recipient, RiskAlertGroupMember.event_id.is_(None)))
    groups = (select(RiskAlertGroupMember.group_id, literal("risk_group"),
                     func.max(RiskIncidentEvent.evaluated_at), func.count())
        .join(RiskIncidentEvent, RiskIncidentEvent.id == RiskAlertGroupMember.event_id)
        .join(RiskAlertDelivery, RiskAlertDelivery.event_id == RiskAlertGroupMember.event_id)
        .where(RiskAlertDelivery.recipient_id == recipient).group_by(RiskAlertGroupMember.group_id))
    reports = select(NotificationRun.id, literal("report").label("kind"), NotificationRun.evaluated_at, empty_count).join(
        ReportDelivery, ReportDelivery.run_id == NotificationRun.id
    ).where(ReportDelivery.recipient_id == recipient, NotificationRun.kind == "report")
    items = union_all(risks, groups, reports).subquery()
    return db.execute(select(items).order_by(items.c.evaluated_at.desc(), items.c.kind, items.c.id)
                      .limit(limit).offset(offset)).mappings().all()


def assigned_risks(recipient: UUID):
    return (select(RiskIncidentEvent, RiskIncident, Material.sku, Material.name, Material.unit)
            .select_from(RiskAlertDelivery)
            .join(RiskIncidentEvent, RiskAlertDelivery.event_id == RiskIncidentEvent.id)
            .join(RiskIncident, RiskIncidentEvent.incident_id == RiskIncident.id)
            .join(Material, RiskIncident.material_id == Material.id)
            .where(RiskAlertDelivery.recipient_id == recipient))


def risk_alert_view(event, incident, sku, name, unit):
    return RiskAlertView(id=event.id, evaluated_at=event.evaluated_at, incident_id=incident.id,
                         material_id=incident.material_id, sku=sku, name=name, unit=unit, action=event.action,
                         first_shortage=event.first_shortage, shortage_quantity=event.shortage_quantity,
                         reasons=event.reasons, closed_at=incident.closed_at)


@router.get("/risk/{notice_id}", response_model=RiskAlertView)
def get_risk_notice(notice_id: UUID, recipient: Recipient, db: Db):
    result = db.execute(assigned_risks(recipient).where(RiskAlertDelivery.event_id == notice_id)).one_or_none()
    if result is None:
        raise HTTPException(404, "Aviso no encontrado")
    return risk_alert_view(*result)


@router.get("/risk_group/{notice_id}", response_model=RiskGroupView)
def get_risk_group(notice_id: UUID, recipient: Recipient, db: Db):
    alerts = [risk_alert_view(*row) for row in db.execute(assigned_risks(recipient)
        .join(RiskAlertGroupMember, RiskAlertGroupMember.event_id == RiskIncidentEvent.id)
        .where(RiskAlertGroupMember.group_id == notice_id).order_by(RiskIncidentEvent.first_shortage, Material.sku))]
    if not alerts:
        raise HTTPException(404, "Aviso no encontrado")
    snapshot = read_snapshot(db, 90)
    materials = {str(alert.material_id) for alert in alerts}
    return RiskGroupView(id=notice_id, evaluated_at=alerts[0].evaluated_at, material_count=len(alerts),
                        local_day=snapshot.local_day, alerts=alerts,
                        recommendations=[row for row in snapshot.recommendations if row.material_id in materials])


@router.get("/report/{notice_id}", response_model=ReportView)
def get_report_notice(notice_id: UUID, recipient: Recipient, db: Db):
    run = db.scalar(select(NotificationRun).join(ReportDelivery, ReportDelivery.run_id == NotificationRun.id)
                    .where(ReportDelivery.recipient_id == recipient, NotificationRun.id == notice_id,
                           NotificationRun.kind == "report"))
    if run is None:
        raise HTTPException(404, "Aviso no encontrado")
    material_ids = {
        UUID(item["material_id"])
        for group in ("recommendations", "active_incidents")
        for item in run.payload[group]
    }
    materials = {
        str(material.id): ReportMaterial(sku=material.sku, name=material.name)
        for material in db.scalars(select(Material).where(Material.id.in_(material_ids)))
    }
    return ReportView(id=run.id, evaluated_at=run.evaluated_at, local_day=run.local_day,
                      materials=materials, **run.payload)
