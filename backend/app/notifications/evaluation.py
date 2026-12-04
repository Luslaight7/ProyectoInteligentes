"""Evalúa el corte operativo y registra los cambios en una transacción."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Role, User
from app.notifications.incidents import Risk, assess, decide
from app.notifications.models import RiskAlertDelivery, RiskAlertGroupMember, RiskIncident, RiskIncidentEvent
from app.replenishment.snapshot import Snapshot, read_snapshot

# Clave reservada para el evaluador de notificaciones en esta base de datos.
EVALUATION_LOCK = 8701002


@dataclass(frozen=True)
class EvaluationResult:
    as_of: datetime
    opened: int
    escalated: int
    closed: int
    queued: int


def lock_evaluation(db: Session) -> None:
    # Tomar el corte después del bloqueo evita aplicar un cálculo viejo tras otro más reciente.
    db.execute(text("SELECT pg_advisory_xact_lock(:scope)"), {"scope": EVALUATION_LOCK})


def evaluate_incidents(db: Session) -> EvaluationResult:
    lock_evaluation(db)
    result = record_incidents(db, read_snapshot(db, 90))
    db.commit()
    return result


def recipient_ids(db: Session) -> list[UUID]:
    return list(db.scalars(select(User.id).where(User.is_active.is_(True), User.role.in_((Role.ADM, Role.COM)))
                           .order_by(User.id).with_for_update(read=True)))


def record_incidents(db: Session, snapshot: Snapshot) -> EvaluationResult:
    active = {incident.material_id: incident for incident in db.scalars(
        select(RiskIncident).where(RiskIncident.closed_at.is_(None)))}
    events = db.scalars(select(RiskIncidentEvent).where(
        RiskIncidentEvent.incident_id.in_([incident.id for incident in active.values()]),
        RiskIncidentEvent.action.in_(("open", "escalate")),
    ).distinct(RiskIncidentEvent.incident_id).order_by(
        RiskIncidentEvent.incident_id, RiskIncidentEvent.sequence.desc()))
    last_notices = {event.incident_id: event for event in events}

    changes = {"open": 0, "escalate": 0, "close": 0}
    alerts = []
    for material in snapshot.projection.materials:
        material_id = UUID(material.material_id)
        incident = active.get(material_id)
        previous = last_notices[incident.id] if incident is not None else None
        baseline = Risk(previous.first_shortage, previous.shortage_quantity) if previous is not None else None
        assessment = assess(material)
        decision = decide(assessment, baseline)
        if decision.action in ("none", "keep"):
            continue
        if incident is None:
            incident = RiskIncident(material_id=material_id, opened_at=snapshot.as_of)
            db.add(incident)
            db.flush()
        if decision.action == "close":
            incident.closed_at = snapshot.as_of
        risk = assessment.risk
        event = RiskIncidentEvent(incident_id=incident.id, sequence=1 if previous is None else previous.sequence + 1,
                                  action=decision.action, evaluated_at=snapshot.as_of, reasons=list(decision.reasons),
                                  first_shortage=risk.first_shortage if risk else None,
                                  shortage_quantity=risk.shortage_quantity if risk else None)
        db.add(event)
        changes[decision.action] += 1
        if decision.action in ("open", "escalate"):
            alerts.append(event)

    queued = 0
    if alerts:
        recipients = recipient_ids(db)
        db.flush()
        if len(alerts) > 1:
            group_id = uuid4()
            db.add_all(RiskAlertGroupMember(event_id=event.id, group_id=group_id) for event in alerts)
        db.add_all(RiskAlertDelivery(event_id=event.id, recipient_id=recipient)
                   for event in alerts for recipient in recipients)
        queued = len(alerts) * len(recipients)
    return EvaluationResult(snapshot.as_of, changes["open"], changes["escalate"], changes["close"], queued)
