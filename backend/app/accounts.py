"""Operaciones compartidas por HTTP y alta inicial; auditoría sin secretos."""

from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import AuditEvent, Role, User
from app.schemas import UserCreate
from app.security import password_hasher


def lock_accounts(db: Session) -> None:
    # Serializa bootstrap y cambios administrativos para proteger el último ADM.
    db.execute(text("SELECT pg_advisory_xact_lock(8701001)"))


def public_snapshot(user: User) -> dict:
    return {"username": user.username, "role": user.role.value, "is_active": user.is_active}


def audit(db, actor, operation, entity_id, reason, correlation_id, *, before=None, after=None):
    db.add(AuditEvent(actor_id=actor.id, actor_role=actor.role.value,
                      operation=operation, entity_id=entity_id, reason=reason,
                      correlation_id=correlation_id, before=before, after=after))


def new_user(db: Session, data: UserCreate) -> User:
    user = User(username=data.username, password_hash=password_hasher.hash(data.password.get_secret_value()),
                role=data.role, is_active=True)
    db.add(user)
    db.flush()
    return user


def bootstrap_admin(db: Session, data: UserCreate) -> User:
    lock_accounts(db)
    if data.role != Role.ADM:
        raise ValueError("El alta inicial debe ser Administrador")
    if db.scalar(select(func.count()).select_from(User)):
        raise ValueError("Ya existen usuarios; usar la administración autenticada")
    user = new_user(db, data)
    audit(db, user, "users.bootstrap", user.id, "Alta inicial local", str(uuid4()),
          after=public_snapshot(user))
    db.commit()
    return user


def recheck_admin(db: Session, actor: User, *, lock: bool = False):
    # FOR SHARE conserva el permiso durante la transacción del catálogo;
    # un cambio concurrente de rol/activación espera hasta su confirmación.
    db.refresh(actor, with_for_update={"read": True} if lock else None)
    if not actor.is_active or actor.role != Role.ADM:
        raise HTTPException(status_code=403, detail="Permiso administrativo ya no disponible")
