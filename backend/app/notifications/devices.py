"""Vínculos Android asociados al usuario autenticado."""

from datetime import datetime
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.accounts import audit
from app.models import AuthSession, Role
from app.notifications.firebase import TargetType
from app.notifications.models import AndroidDevice
from app.schemas import InputModel
from app.security import Identity, unauthorized

PUSH_ROLES = (Role.ADM, Role.COM)


class DeviceInput(InputModel):
    installation_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{16,128}$", repr=False)
    registration_token: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_:-]{20,512}$", repr=False)

    @model_validator(mode="after")
    def validate_target(self):
        if (self.installation_id is None) == (self.registration_token is None):
            raise ValueError("Indica un FID o un token de registro")
        return self


class DeviceView(BaseModel):
    id: UUID
    registered_at: datetime


def register_device(db: Session, identity: Identity, data: DeviceInput, correlation: str) -> DeviceView:
    actor, session = identity.user, identity.session
    db.refresh(actor, with_for_update={"read": True})
    db.refresh(session, with_for_update={"read": True})
    if not actor.is_active or session.revoked_at is not None:
        raise unauthorized()
    if actor.role not in PUSH_ROLES:
        raise HTTPException(403, "Avisos Android reservados a Administración y Compras")
    target_type: TargetType = "fid" if data.installation_id is not None else "token"
    target = data.installation_id or data.registration_token
    lock = int.from_bytes(sha256(b"android-device:" + target.encode()).digest()[:8], "big", signed=True)
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})
    device = db.scalar(select(AndroidDevice).where(AndroidDevice.installation_id == target,
                                                    AndroidDevice.revoked_at.is_(None)).with_for_update())
    if device is not None:
        previous = db.get(AuthSession, device.session_id)
        if previous.revoked_at is not None:
            device.revoked_at = func.clock_timestamp()
            db.flush()
            device = None
        elif device.user_id != actor.id:
            raise HTTPException(409, "La instalación está vinculada a otra cuenta")
        elif device.target_type != target_type:
            raise HTTPException(409, "El destino ya está registrado con otro método")
        elif device.session_id != session.id:
            device.session_id = session.id
            audit(db, actor, "notifications.device.renewed", device.id, "Sesión renovada", correlation)
    if device is None:
        device = AndroidDevice(installation_id=target, target_type=target_type, user_id=actor.id, session_id=session.id)
        db.add(device)
        db.flush()
        audit(db, actor, "notifications.device.registered", device.id, "Vínculo Android", correlation,
              after={"active": True})
    result = DeviceView(id=device.id, registered_at=device.registered_at)
    db.commit()
    return result


def revoke_device(db: Session, identity: Identity, device_id: UUID, correlation: str) -> None:
    device = db.scalar(select(AndroidDevice).where(AndroidDevice.id == device_id,
                        AndroidDevice.user_id == identity.user.id).with_for_update())
    if device is None:
        raise HTTPException(404, "Instalación no encontrada")
    if device.revoked_at is None:
        device.revoked_at = func.clock_timestamp()
        audit(db, identity.user, "notifications.device.revoked", device.id, "Desvincular Android", correlation,
              before={"active": True}, after={"active": False})
    db.commit()
