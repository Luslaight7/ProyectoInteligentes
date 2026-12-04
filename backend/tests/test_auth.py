"""CA-SEC-05/06/10 en identidad; permisos empresariales se prueban en sus fases."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuthSession, User
from app.security import AUDIENCE, ISSUER


@pytest.mark.parametrize("path", ["/auth/me", "/users"])
def test_unauthenticated_is_401(system, path):
    response = system.client.get(path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("username", ["admin", "inexistente"])
def test_bad_password_generic_error(system, username):
    response = system.client.post("/auth/login", json={"username": username, "password": "wrong"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Credenciales inválidas o sesión expirada"


def test_login_profile_hash_and_logout(system):
    token = system.login()
    headers = {"Authorization": "Bearer " + token}
    response = system.client.get("/auth/me", headers=headers)
    assert response.status_code == 200
    assert response.json()["role"] == "ADM"
    assert "password" not in response.text
    with Session(system.engine) as db:
        user = db.get(User, system.users["admin"])
        assert user.password_hash.startswith("$argon2id$")
        assert system.password not in user.password_hash
    assert system.client.post("/auth/logout", headers=headers).status_code == 204
    assert system.client.get("/auth/me", headers=headers).status_code == 401


@pytest.mark.parametrize("case", ["expired", "wrong_signature", "wrong_audience", "missing_exp", "unknown_session", "wrong_user"])
def test_invalid_token_rejected(system, case):
    token = system.login()
    key = system.settings.jwt_secret.get_secret_value()
    claims = jwt.decode(token, key, algorithms=["HS256"], audience=AUDIENCE, issuer=ISSUER)
    if case == "expired":
        claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
    elif case == "wrong_signature":
        key = "different-signature-key-that-is-at-least-32-characters"
    elif case == "wrong_audience":
        claims["aud"] = "other-client"
    elif case == "missing_exp":
        del claims["exp"]
    elif case == "unknown_session":
        claims["jti"] = str(uuid4())
    elif case == "wrong_user":
        claims["sub"] = str(system.users["compras"])
    invalid = jwt.encode(claims, key, algorithm="HS256")
    assert system.client.get("/auth/me", headers={"Authorization": "Bearer " + invalid}).status_code == 401


def test_session_expiry_checked_in_database(system):
    headers = system.headers()
    with Session(system.engine) as db:
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == system.users["admin"]))
        session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert system.client.get("/auth/me", headers=headers).status_code == 401


def test_extra_fields_do_not_leak_password(system, caplog):
    secret = "not-a-real-password-sensitive-marker"
    response = system.client.post("/auth/login", json={"username": "admin", "password": secret, "role": "ADM"})
    assert response.status_code == 422
    assert secret not in response.text + caplog.text
    assert all("input" not in error for error in response.json()["detail"])


def test_login_response_not_cacheable(system):
    response = system.client.post("/auth/login", json={"username": "admin", "password": system.password})
    assert response.headers["cache-control"] == "no-store"
