"""Incidentes, cambios registrados y avisos por destinatario."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, Identity, Index, Integer, Numeric, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RiskIncident(Base):
    __tablename__ = "risk_incidents"
    __table_args__ = (
        Index("uq_risk_incidents_active_material", "material_id", unique=True, postgresql_where=text("closed_at IS NULL")),
        CheckConstraint("closed_at >= opened_at", name="chronology"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    material_id: Mapped[UUID] = mapped_column(ForeignKey("materials.id"), index=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RiskIncidentEvent(Base):
    __tablename__ = "risk_incident_events"
    __table_args__ = (
        UniqueConstraint("incident_id", "sequence", name="uq_risk_incident_event_sequence"),
        CheckConstraint("sequence > 0", name="sequence_positive"),
        CheckConstraint(
            "(action = 'close' AND first_shortage IS NULL AND shortage_quantity IS NULL) OR "
            "(action IN ('open','escalate') AND first_shortage IS NOT NULL "
            "AND shortage_quantity IS NOT NULL AND shortage_quantity > 0)", name="event_risk"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("risk_incidents.id"))
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(8))
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_shortage: Mapped[date | None] = mapped_column(Date)
    shortage_quantity: Mapped[Decimal | None] = mapped_column(Numeric())
    reasons: Mapped[list[str]] = mapped_column(JSONB)


class RiskAlertDelivery(Base):
    __tablename__ = "risk_alert_deliveries"

    event_id: Mapped[UUID] = mapped_column(ForeignKey("risk_incident_events.id"), primary_key=True)
    recipient_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)


class RiskAlertGroupMember(Base):
    __tablename__ = "risk_alert_group_members"

    event_id: Mapped[UUID] = mapped_column(ForeignKey("risk_incident_events.id"), primary_key=True)
    group_id: Mapped[UUID] = mapped_column(index=True)


class NotificationRun(Base):
    __tablename__ = "notification_runs"
    __table_args__ = (
        UniqueConstraint("kind", "local_day", name="uq_notification_runs_kind_day"),
        CheckConstraint("kind IN ('evaluation','report')", name="kind_valid"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(10))
    local_day: Mapped[date] = mapped_column(Date)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB)


class ReportDelivery(Base):
    __tablename__ = "notification_report_deliveries"

    run_id: Mapped[UUID] = mapped_column(ForeignKey("notification_runs.id"), primary_key=True)
    recipient_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True, index=True)


class RecheckRequest(Base):
    __tablename__ = "notification_recheck_requests"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)


class AndroidDevice(Base):
    __tablename__ = "notification_android_devices"
    __table_args__ = (
        CheckConstraint("target_type IN ('fid','token')", name="target_type_valid"),
        Index("uq_notification_android_devices_active_fid", "installation_id", unique=True,
              postgresql_where=text("revoked_at IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    installation_id: Mapped[str] = mapped_column(String(512))
    target_type: Mapped[str] = mapped_column(String(5), server_default="fid")
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("auth_sessions.id"))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AndroidDelivery(Base):
    __tablename__ = "notification_android_deliveries"
    __table_args__ = (
        CheckConstraint("(risk_event_id IS NULL) <> (report_run_id IS NULL)", name="one_notice"),
        CheckConstraint("state IN ('pending','sending','accepted','rejected','uncertain','unregistered','disabled','expired')",
                        name="state_valid"),
        CheckConstraint("attempts BETWEEN 0 AND 5", name="attempts_valid"),
        UniqueConstraint("device_id", "risk_event_id", name="uq_android_delivery_risk"),
        UniqueConstraint("device_id", "report_run_id", name="uq_android_delivery_report"),
        Index("ix_android_delivery_state_due", "state", "next_attempt_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=func.gen_random_uuid())
    device_id: Mapped[UUID] = mapped_column(ForeignKey("notification_android_devices.id"))
    risk_event_id: Mapped[UUID | None] = mapped_column(ForeignKey("risk_incident_events.id"))
    report_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("notification_runs.id"))
    state: Mapped[str] = mapped_column(String(12), server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    provider_message_id: Mapped[str | None] = mapped_column(String(512))
