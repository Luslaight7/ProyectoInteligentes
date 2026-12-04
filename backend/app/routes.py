"""Rutas de Fase 1: identidad y administración mínima, sin inventario todavía."""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts import audit, lock_accounts, new_user, public_snapshot, recheck_admin
from app.database import get_db
from app.models import AuthSession, Role, User
from app.schemas import Login, TokenView, UserCreate, UserUpdate, UserView
from app.security import (AUDIENCE, ISSUER, Identity, current_identity, dummy_hash,
                          password_hasher, require_admin, unauthorized)

router = APIRouter()
Db = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[Identity, Depends(current_identity)]
Admin = Annotated[Identity, Depends(require_admin)]


@router.post("/auth/login", response_model=TokenView, tags=["Sesión"])
def login(data: Login, request: Request, response: Response, db: Db):
    # El bloqueo coordina login con desactivación/cambio de rol del usuario.
    user = db.scalar(select(User).where(User.username == data.username).with_for_update())
    valid = password_hasher.verify(data.password.get_secret_value(), user.password_hash if user else dummy_hash)
    if user is None or not valid or not user.is_active:
        raise unauthorized()
    now = datetime.now(UTC)
    lifetime = request.app.state.settings.access_token_minutes * 60
    session = AuthSession(id=uuid4(), user_id=user.id, expires_at=now + timedelta(seconds=lifetime))
    db.add(session)
    audit(db, user, "auth.login", session.id, "Inicio de sesión", request.state.request_id)
    token = jwt.encode({"sub": str(user.id), "jti": str(session.id), "iat": now,
                        "nbf": now, "exp": session.expires_at, "iss": ISSUER, "aud": AUDIENCE},
                       request.app.state.settings.jwt_secret.get_secret_value(), algorithm="HS256")
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return TokenView(access_token=token, expires_in=lifetime)


@router.get("/auth/me", response_model=UserView, tags=["Sesión"])
def me(identity: Authenticated):
    return identity.user


@router.post("/auth/logout", status_code=204, tags=["Sesión"])
def logout(identity: Authenticated, request: Request, db: Db):
    changed = db.execute(update(AuthSession).where(
        AuthSession.id == identity.session.id, AuthSession.revoked_at.is_(None)
    ).values(revoked_at=datetime.now(UTC))).rowcount
    if changed:
        audit(db, identity.user, "auth.logout", identity.session.id,
              "Cierre de sesión", request.state.request_id)
    db.commit()
    return Response(status_code=204)


@router.get("/users", response_model=list[UserView], tags=["Usuarios"])
def list_users(identity: Admin, db: Db, limit: int = Query(50, ge=1, le=100),
               offset: int = Query(0, ge=0)):
    return db.scalars(select(User).order_by(User.username).limit(limit).offset(offset)).all()


@router.post("/users", response_model=UserView, status_code=201, tags=["Usuarios"])
def create_user(data: UserCreate, identity: Admin, request: Request, db: Db):
    lock_accounts(db)
    recheck_admin(db, identity.user)
    try:
        user = new_user(db, data)
        audit(db, identity.user, "users.create", user.id, "Alta de usuario",
              request.state.request_id, after=public_snapshot(user))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Usuario ya existente o datos incompatibles") from None
    return user


@router.patch("/users/{user_id}", response_model=UserView, tags=["Usuarios"])
def update_user(user_id: UUID, data: UserUpdate, identity: Admin, request: Request, db: Db):
    if data.role is None and data.is_active is None:
        raise HTTPException(status_code=422, detail="Indicar rol o estado activo")
    lock_accounts(db)
    recheck_admin(db, identity.user)
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    before = public_snapshot(user)
    next_role = data.role if data.role is not None else user.role
    next_active = data.is_active if data.is_active is not None else user.is_active
    if user.is_active and user.role == Role.ADM and (not next_active or next_role != Role.ADM):
        admins = db.scalar(select(func.count()).select_from(User).where(User.role == Role.ADM, User.is_active))
        if admins <= 1:
            raise HTTPException(status_code=409, detail="Debe conservarse un administrador activo")
    # Auditar antes de alterar el objeto si el administrador se modifica a sí mismo.
    after = {"username": user.username, "role": next_role.value, "is_active": next_active}
    audit(db, identity.user, "users.update", user.id, data.reason,
          request.state.request_id, before=before, after=after)
    user.role, user.is_active = next_role, next_active
    if before != after:
        db.execute(update(AuthSession).where(AuthSession.user_id == user.id,
                   AuthSession.revoked_at.is_(None)).values(revoked_at=datetime.now(UTC)))
    db.commit()
    return user
