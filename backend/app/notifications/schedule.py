"""Ejecuta evaluaciones y reportes al vencer un horario o cambiar los datos."""

from dataclasses import asdict, dataclass
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.notifications.evaluation import lock_evaluation, recipient_ids, record_incidents
from app.notifications.models import NotificationRun, RecheckRequest, ReportDelivery, RiskIncident
from app.replenishment.forecasts import LOCAL_ZONE
from app.replenishment.snapshot import Snapshot, read_snapshot

MEXICO_CITY = ZoneInfo(LOCAL_ZONE)


@dataclass(frozen=True)
class TickResult:
    evaluated: bool
    report_recipients: int
    processed_changes: int


def due_slots(now: datetime) -> tuple[str, ...]:
    if now.utcoffset() is None:
        raise ValueError("El instante del programador debe incluir zona horaria")
    local = now.astimezone(MEXICO_CITY)
    slots = []
    if local.time() >= time(7):
        slots.append("evaluation")
    if local.weekday() in (1, 3) and local.time() >= time(10):
        slots.append("report")
    return tuple(slots)


def write_report(db: Session, snapshot: Snapshot, local_day: date) -> int:
    recommendations = [
        item for item in snapshot.recommendations
        if item.critical_risk or (item.quantity is not None and item.quantity > 0)
    ]
    incidents = db.execute(select(RiskIncident.id, RiskIncident.material_id)
                           .where(RiskIncident.closed_at.is_(None)).order_by(RiskIncident.material_id))
    payload = {
        "recommendations": jsonable_encoder(recommendations, custom_encoder={Decimal: str}),
        "active_incidents": [{"incident_id": str(incident_id), "material_id": str(material_id)}
                             for incident_id, material_id in incidents],
    }
    report = NotificationRun(kind="report", local_day=local_day, evaluated_at=snapshot.as_of, payload=payload)
    db.add(report)
    db.flush()
    recipients = recipient_ids(db)
    db.add_all(ReportDelivery(run_id=report.id, recipient_id=recipient) for recipient in recipients)
    return len(recipients)


def run_due(db: Session, *, now: datetime | None = None) -> TickResult:
    lock_evaluation(db)
    now = db.scalar(select(func.clock_timestamp())) if now is None else now
    slots = due_slots(now)
    local_day = now.astimezone(MEXICO_CITY).date()
    completed = set(db.scalars(select(NotificationRun.kind).where(NotificationRun.local_day == local_day)))
    due = set(slots) - completed
    requests = db.scalars(select(RecheckRequest.id).order_by(RecheckRequest.id).limit(1000)).all()
    evaluate = bool(requests) or "evaluation" in due
    if not due and not requests:
        db.commit()
        return TickResult(False, 0, 0)

    snapshot = read_snapshot(db, 90)
    if evaluate:
        result = record_incidents(db, snapshot)
        if "evaluation" in due:
            record = {"opened": result.opened, "escalated": result.escalated,
                      "closed": result.closed, "queued": result.queued}
            db.add(NotificationRun(kind="evaluation", local_day=local_day,
                                   evaluated_at=snapshot.as_of, payload=record))
    recipients = write_report(db, snapshot, local_day) if "report" in due else 0
    if requests:
        # Conservar solicitudes que entraron después de obtener la lista, incluso con un ID menor.
        db.execute(delete(RecheckRequest).where(RecheckRequest.id.in_(requests)))
    db.commit()
    return TickResult(evaluate, recipients, len(requests))
