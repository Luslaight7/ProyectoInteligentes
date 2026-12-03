"""Cola de avisos Android basada en la bandeja y con exclusión entre procesos."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import AuthSession, User
from app.notifications.devices import PUSH_ROLES
from app.notifications.firebase import PushKind, PushResult, TargetType
from app.notifications.models import AndroidDelivery, AndroidDevice, NotificationRun, ReportDelivery, RiskAlertDelivery, RiskIncidentEvent

MAX_ATTEMPTS = 5
NOTICE_LIFETIME = timedelta(hours=1)
STALE_SENDING = timedelta(minutes=2)
Sender = Callable[[str, UUID, PushKind, int, TargetType], PushResult]


def stage_deliveries(db: Session) -> None:
    now = db.scalar(select(func.clock_timestamp()))
    for receipt, notice, key, column in (
        (RiskAlertDelivery, RiskIncidentEvent, RiskAlertDelivery.event_id, "risk_event_id"),
        (ReportDelivery, NotificationRun, ReportDelivery.run_id, "report_run_id"),
    ):
        candidates = (
            select(AndroidDevice.id, notice.id, notice.evaluated_at + NOTICE_LIFETIME)
            .select_from(receipt).join(notice, key == notice.id)
            .join(AndroidDevice, AndroidDevice.user_id == receipt.recipient_id)
            .join(User, User.id == AndroidDevice.user_id)
            .join(AuthSession, AuthSession.id == AndroidDevice.session_id)
            .where(User.is_active, User.role.in_(PUSH_ROLES), AndroidDevice.revoked_at.is_(None),
                   AuthSession.revoked_at.is_(None), notice.evaluated_at >= now - NOTICE_LIFETIME,
                   notice.evaluated_at >= AndroidDevice.registered_at)
        )
        db.execute(insert(AndroidDelivery).from_select(
            ["device_id", column, "expires_at"], candidates).on_conflict_do_nothing())
    db.execute(update(AndroidDelivery).where(
        AndroidDelivery.state == "pending", AndroidDelivery.expires_at <= now,
    ).values(state="expired"))
    db.execute(update(AndroidDelivery).where(
        AndroidDelivery.state == "sending", AndroidDelivery.attempted_at <= now - STALE_SENDING,
    ).values(state="uncertain"))
    db.commit()


def retry_time(now: datetime, attempt: int, retry_after: str | None) -> datetime:
    next_time = now + timedelta(seconds=60 * 2 ** (attempt - 1))
    if not retry_after:
        return next_time
    try:
        if retry_after.isdecimal():
            provider_time = now + timedelta(seconds=min(3600, int(retry_after)))
        else:
            provider_time = parsedate_to_datetime(retry_after).astimezone(UTC)
        return max(next_time, provider_time)
    except (ValueError, OverflowError, TypeError):
        return next_time


def claim_delivery(db: Session) -> UUID | None:
    claim = db.scalar(select(AndroidDelivery).where(
        AndroidDelivery.state == "pending", AndroidDelivery.next_attempt_at <= func.clock_timestamp(),
        AndroidDelivery.expires_at > func.clock_timestamp(),
    ).order_by(AndroidDelivery.next_attempt_at, AndroidDelivery.id).limit(1).with_for_update(skip_locked=True))
    if claim is None:
        db.commit()
        return None
    claim.state = "sending"
    claim.attempts += 1
    claim.attempted_at = func.clock_timestamp()
    delivery_id = claim.id
    db.commit()
    return delivery_id


def deliver_one(db: Session, sender: Sender) -> str | None:
    delivery_id = claim_delivery(db)
    if delivery_id is None:
        return None
    delivery = db.scalar(select(AndroidDelivery).where(AndroidDelivery.id == delivery_id).with_for_update())
    if delivery.state != "sending":
        db.commit()
        return delivery.state

    device = db.scalar(select(AndroidDevice).join(User, User.id == AndroidDevice.user_id)
                       .join(AuthSession, AuthSession.id == AndroidDevice.session_id)
                       .where(AndroidDevice.id == delivery.device_id, User.is_active, User.role.in_(PUSH_ROLES),
                              AuthSession.revoked_at.is_(None), AndroidDevice.revoked_at.is_(None))
                       .with_for_update())
    now = db.scalar(select(func.clock_timestamp()))
    ttl_seconds = int((delivery.expires_at - now).total_seconds())
    if device is None:
        delivery.state = "disabled"
    elif ttl_seconds <= 0:
        delivery.state = "expired"
    else:
        if delivery.risk_event_id is not None:
            result = sender(device.installation_id, delivery.risk_event_id, "risk", ttl_seconds, device.target_type)
        else:
            result = sender(device.installation_id, delivery.report_run_id, "report", ttl_seconds, device.target_type)
        apply_delivery_result(delivery, device, result, db.scalar(select(func.clock_timestamp())))
    state = delivery.state
    db.commit()
    return state


def apply_delivery_result(delivery: AndroidDelivery, device: AndroidDevice, result: PushResult,
                          now: datetime) -> None:
    if result.status == "retryable":
        next_time = retry_time(now, delivery.attempts, result.retry_after)
        if delivery.attempts >= MAX_ATTEMPTS or next_time >= delivery.expires_at:
            delivery.state = "expired"
        else:
            delivery.next_attempt_at = next_time
            delivery.state = "pending"
        return
    delivery.state = result.status
    if result.status == "accepted" and result.provider_message_id:
        delivery.provider_message_id = result.provider_message_id[:512]
    if result.status == "unregistered":
        device.revoked_at = now
