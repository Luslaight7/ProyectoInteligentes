"""Permisos, auditoría y rollback de las operaciones de cuentas de Fase 1."""

import json
from uuid import UUID

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.accounts import bootstrap_admin
from app.models import AuditEvent, AuthSession, Role, User
from app.schemas import UserCreate


@pytest.mark.parametrize("name", ["compras", "almacen", "produccion"])
def test_non_admin_denied(system, name):
    headers = system.headers(name)
    assert system.client.get("/users", headers=headers).status_code == 403
    assert system.client.post("/users", headers=headers,
        json={"username": "otro", "password": system.password, "role": "ADM"}).status_code == 403
    assert system.client.patch(f'/users/{system.users[name]}', headers=headers,
        json={"role": "ADM", "reason": "Intento de escalamiento"}).status_code == 403


def test_create_user_unique_audited_and_paginated(system):
    headers = system.headers()
    body = {"username": "segundo_admin", "password": system.password, "role": "ADM"}
    response = system.client.post("/users", headers=headers, json=body)
    assert response.status_code == 201
    assert "password" not in response.text
    assert system.client.post("/users", headers=headers, json=body).status_code == 409
    assert len(system.client.get("/users?limit=2&offset=1", headers=headers).json()) == 2
    with Session(system.engine) as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.operation == "users.create")).all()
        assert len(events) == 1
        assert events[0].correlation_id == response.headers["x-request-id"]
        assert events[0].actor_id == system.users["admin"]
        assert events[0].after["role"] == "ADM"
        assert system.password not in json.dumps(events[0].after)


def test_disable_revokes_session_and_reenable_does_not_restore_it(system):
    admin_headers = system.headers()
    old_headers = system.headers("compras")
    target = f'/users/{system.users["compras"]}'
    assert system.client.patch(target, headers=admin_headers,
        json={"is_active": False, "reason": "Baja de demostración"}).status_code == 200
    assert system.client.get("/auth/me", headers=old_headers).status_code == 401
    assert system.client.post("/auth/login", json={"username": "compras", "password": system.password}).status_code == 401
    assert system.client.patch(target, headers=admin_headers,
        json={"is_active": True, "reason": "Reactivación"}).status_code == 200
    assert system.client.get("/auth/me", headers=old_headers).status_code == 401
    assert system.client.get("/auth/me", headers=system.headers("compras")).status_code == 200


def test_role_change_revokes_old_token(system):
    admin_headers = system.headers()
    previous_headers = system.headers("compras")
    response = system.client.patch(f'/users/{system.users["compras"]}', headers=admin_headers,
        json={"role": "ADM", "reason": "Asignación administrativa"})
    assert response.status_code == 200
    assert system.client.get("/users", headers=previous_headers).status_code == 401
    assert system.client.get("/users", headers=system.headers("compras")).status_code == 200


def test_role_is_checked_in_database(system):
    headers = system.headers()
    with Session(system.engine) as db:
        user = db.get(User, system.users["admin"])
        user.role = Role.COM
        db.commit()
    assert system.client.get("/users", headers=headers).status_code == 403


@pytest.mark.parametrize("changes", [{"is_active": False}, {"role": "COM"}])
def test_last_admin_protected(system, changes):
    headers = system.headers()
    response = system.client.patch(f'/users/{system.users["admin"]}', headers=headers,
                                   json={**changes, "reason": "Prueba de último administrador"})
    assert response.status_code == 409
    assert system.client.get("/auth/me", headers=headers).json()["role"] == "ADM"


def test_bootstrap_cannot_run_twice(system):
    with Session(system.engine) as db:
        with pytest.raises(ValueError):
            bootstrap_admin(db, UserCreate(username="nuevo", password=system.password, role=Role.ADM))
        db.rollback()
        assert db.scalar(select(func.count()).select_from(User)) == 4


def test_operation_and_audit_rollback_together(system, monkeypatch, caplog):
    headers = system.headers()
    def failed_audit(*args, **kwargs):
        raise SQLAlchemyError("sensitive-password-marker")
    monkeypatch.setattr("app.routes.audit", failed_audit)
    response = system.client.post("/users", headers=headers,
        json={"username": "rollback_user", "password": system.password, "role": "COM"})
    assert response.status_code == 503
    assert "sensitive-password-marker" not in response.text + caplog.text
    with Session(system.engine) as db:
        assert db.scalar(select(User).where(User.username == "rollback_user")) is None


@pytest.mark.parametrize("role,username", [("BAD", "validuser"), ("ADM", "UPPERCASE")])
def test_database_constraints_reject_invalid_values(system, role, username):
    with Session(system.engine) as db:
        with pytest.raises(IntegrityError):
            db.execute(text("INSERT INTO users (id, username, password_hash, role) VALUES (:id, :name, :hash, :role)"),
                       {"id": UUID(int=1), "name": username, "hash": "not-a-real-password-hash", "role": role})
            db.commit()
        db.rollback()


def test_invalid_role_http_rejected(system):
    response = system.client.post("/users", headers=system.headers(),
        json={"username": "invalidrole", "password": system.password, "role": "ROOT"})
    assert response.status_code == 422
    assert system.password not in response.text


def test_concurrent_duplicate_user_has_one_effect(system):
    from concurrent.futures import ThreadPoolExecutor
    headers = system.headers()
    body = {"username": "concurrente", "password": system.password, "role": "COM"}
    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(lambda _: system.client.post("/users", headers=headers, json=body).status_code, range(2)))
    assert sorted(outcomes) == [201, 409]
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(User).where(User.username == "concurrente")) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.operation == "users.create")) == 1


def test_two_admins_cannot_concurrently_remove_all_admins(system):
    from concurrent.futures import ThreadPoolExecutor
    first = system.headers()
    created = system.client.post("/users", headers=first,
        json={"username": "segundo", "password": system.password, "role": "ADM"})
    assert created.status_code == 201
    second = system.headers("segundo")
    operations = [(first, created.json()["id"]), (second, str(system.users["admin"]))]
    def disable(pair):
        headers, target = pair
        return system.client.patch(f"/users/{target}", headers=headers,
            json={"is_active": False, "reason": "Prueba concurrente"}).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(disable, operations))
    assert outcomes.count(200) == 1
    assert all(code in (200, 401, 403, 409) for code in outcomes)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(User).where(User.role == Role.ADM, User.is_active)) == 1
