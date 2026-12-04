"""Criptografía de bibliotecas revisadas; roles y revocación desde PostgreSQL."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuthSession, Role, User

password_hasher = PasswordHash.recommended()
# Evita una vía de respuesta rápida cuando el nombre de usuario no existe.
dummy_hash = password_hasher.hash("dummy-value-not-an-account-password")
bearer = HTTPBearer(auto_error=False)
ISSUER = "inventario-inteligente"
AUDIENCE = "inventario-clientes"


def unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Credenciales inválidas o sesión expirada",
                         headers={"WWW-Authenticate": "Bearer"})


@dataclass
class Identity:
    user: User
    session: AuthSession


def current_identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
) -> Identity:
    if credentials is None:
        raise unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials, request.app.state.settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER,
            options={"require": ["sub", "jti", "exp", "iat", "nbf", "iss", "aud"]},
        )
        user_id, session_id = UUID(claims["sub"]), UUID(claims["jti"])
    except (jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        raise unauthorized() from None
    session = db.get(AuthSession, session_id)
    user = db.get(User, user_id)
    if (session is None or user is None or session.user_id != user.id or
            session.revoked_at is not None or session.expires_at <= datetime.now(UTC) or
            not user.is_active):
        raise unauthorized()
    return Identity(user=user, session=session)


def require_admin(identity: Annotated[Identity, Depends(current_identity)]) -> Identity:
    if identity.user.role != Role.ADM:
        raise HTTPException(status_code=403, detail="Operación reservada a Administración")
    return identity
