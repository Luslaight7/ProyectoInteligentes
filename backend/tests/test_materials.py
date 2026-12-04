"""Catálogo real en PostgreSQL; no prueba movimientos aún no implementados."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.accounts import bootstrap_admin, recheck_admin
from app.materials.models import Material
from app.models import AuditEvent, Role, User
from app.schemas import UserCreate
from conftest import migrate

MATERIAL = {"sku": "MAT-001", "name": "Tornillo galvanizado", "unit": "pza"}


def create(system, headers, **changes):
    response = system.client.post("/materials", headers=headers, json={**MATERIAL, **changes})
    assert response.status_code == 201, response.text
    return response


@pytest.mark.parametrize("name", ["admin", "compras", "almacen", "produccion"])
def test_all_roles_can_read(system, name):
    material_id = create(system, system.headers()).json()["id"]
    headers = system.headers(name)
    assert system.client.get("/materials", headers=headers).json()[0]["id"] == material_id
    assert system.client.get(f"/materials/{material_id}", headers=headers).status_code == 200
    units = system.client.get("/materials/units", headers=headers)
    assert units.status_code == 200
    assert {u["code"]: u["decimal_places"] for u in units.json()} == {"pza": 0, "kg": 3, "m": 3}


@pytest.mark.parametrize("name", ["compras", "almacen", "produccion"])
def test_non_admin_cannot_change_catalogue(system, name):
    material_id = create(system, system.headers()).json()["id"]
    headers = system.headers(name)
    assert system.client.post("/materials", headers=headers,
                              json={**MATERIAL, "sku": "FORBIDDEN"}).status_code == 403
    assert system.client.patch(f"/materials/{material_id}", headers=headers,
                              json={"is_active": False, "reason": "No autorizado"}).status_code == 403
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(Material)) == 1
        assert db.get(Material, UUID(material_id)).is_active is True
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "materials.update")) == 0


def test_catalogue_requires_session(system):
    for path in ["/materials", "/materials/units", f"/materials/{uuid4()}"]:
        assert system.client.get(path).status_code == 401
    assert system.client.post("/materials", json=MATERIAL).status_code == 401
    assert system.client.patch(f"/materials/{uuid4()}",
        json={"is_active": False, "reason": "Sin sesión"}).status_code == 401


@pytest.mark.parametrize("unit", ["pza", "kg", "m"])
def test_create_audited_unique_material(system, unit):
    headers = system.headers()
    response = create(system, headers, unit=unit, name="  Material de prueba  ")
    body = response.json()
    assert body["name"] == "Material de prueba"
    assert body["unit"] == unit and body["is_active"] is True
    assert "stock" not in body
    assert system.client.post("/materials", headers=headers, json=MATERIAL).status_code == 409
    with Session(system.engine) as db:
        event = db.scalars(select(AuditEvent).where(AuditEvent.operation == "materials.create")).one()
        assert event.actor_id == system.users["admin"] and event.actor_role == "ADM"
        assert event.entity_id == UUID(body["id"])
        assert event.correlation_id == response.headers["x-request-id"]
        assert event.reason == "Alta de material" and event.occurred_at is not None
        assert event.before is None
        assert event.after == {**MATERIAL, "name": "Material de prueba", "unit": unit, "is_active": True}


@pytest.mark.parametrize("changes", [
    {"sku": "mat-001"}, {"sku": "MAT 001"}, {"sku": "X" * 41},
    {"sku": "MAT-001\n"}, {"name": "   \t"}, {"name": "X" * 121},
    {"unit": "caja"}, {"unit": None}, {"stock": 100}, {"is_active": True},
])
def test_invalid_create_has_no_effect(system, changes):
    assert system.client.post("/materials", headers=system.headers(),
                              json={**MATERIAL, **changes}).status_code == 422
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(Material)) == 0


def test_update_deactivate_and_reactivate_preserve_history(system):
    headers = system.headers()
    body = create(system, headers).json()
    path = f'/materials/{body["id"]}'
    changed = system.client.patch(path, headers=headers,
        json={"name": "Tornillo M6", "is_active": False, "reason": "Cambio de catálogo"})
    assert changed.status_code == 200
    assert changed.json()["created_at"] == body["created_at"]
    assert changed.json()["updated_at"] >= body["updated_at"]
    assert system.client.get(path, headers=headers).json()["is_active"] is False
    assert system.client.get("/materials?is_active=true", headers=headers).json() == []
    assert system.client.get("/materials?is_active=false", headers=headers).json()[0]["id"] == body["id"]
    assert system.client.post("/materials", headers=headers, json=MATERIAL).status_code == 409
    assert system.client.delete(path, headers=headers).status_code == 405
    assert system.client.patch(path, headers=headers,
        json={"is_active": True, "reason": "Reactivar material"}).status_code == 200
    # Repetir el mismo valor no inventa un cambio ni otra auditoría.
    assert system.client.patch(path, headers=headers,
        json={"is_active": True, "reason": "Reintento"}).status_code == 200
    with Session(system.engine) as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.operation == "materials.update")
                            .order_by(AuditEvent.occurred_at)).all()
        assert len(events) == 2
        assert events[0].before == {**MATERIAL, "is_active": True}
        assert events[0].after == {**MATERIAL, "name": "Tornillo M6", "is_active": False}
        assert events[1].before == events[0].after and events[1].after["is_active"] is True
        assert events[0].reason == "Cambio de catálogo"
        assert events[0].correlation_id == changed.headers["x-request-id"]


@pytest.mark.parametrize("body", [
    {"reason": "Sin cambios"}, {"name": None, "reason": "Nombre nulo"},
    {"is_active": None, "reason": "Estado nulo"}, {"is_active": "false", "reason": "Texto"},
    {"name": "Otro", "reason": "   "}, {"name": "Otro"},
    {"unit": "kg", "reason": "Unidad nueva"}, {"sku": "OTRO", "reason": "Código nuevo"},
])
def test_invalid_update_has_no_effect(system, body):
    headers = system.headers()
    material_id = create(system, headers).json()["id"]
    path = f"/materials/{material_id}"
    assert system.client.patch(path, headers=headers, json=body).status_code == 422
    assert system.client.get(path, headers=headers).json()["name"] == MATERIAL["name"]
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "materials.update")) == 0


def test_filter_pagination_and_missing_material(system):
    headers = system.headers()
    for sku, unit in [("C", "m"), ("A", "kg"), ("B", "kg")]:
        create(system, headers, sku=sku, unit=unit)
    assert [m["sku"] for m in system.client.get("/materials?limit=1&offset=1", headers=headers).json()] == ["B"]
    assert [m["sku"] for m in system.client.get("/materials?unit=kg", headers=headers).json()] == ["A", "B"]
    for query in ["limit=101", "limit=0", "offset=-1", "unit=caja"]:
        assert system.client.get("/materials?" + query, headers=headers).status_code == 422
    assert system.client.get(f"/materials/{uuid4()}", headers=headers).status_code == 404
    assert system.client.patch(f"/materials/{uuid4()}", headers=headers,
        json={"name": "No existe", "reason": "Prueba"}).status_code == 404


@pytest.mark.parametrize("operation", ["create", "update"])
def test_audit_failure_rolls_back_catalogue(system, monkeypatch, operation):
    headers = system.headers()
    existing = create(system, headers).json()

    def failed_audit(db, *args, **kwargs):
        db.flush()  # El fallo ocurre después de escribir, antes de confirmar.
        raise SQLAlchemyError("Fallo simulado")

    monkeypatch.setattr("app.materials.routes.audit", failed_audit)
    if operation == "create":
        response = system.client.post("/materials", headers=headers, json={**MATERIAL, "sku": "ROLLBACK"})
    else:
        response = system.client.patch(f'/materials/{existing["id"]}', headers=headers,
                                      json={"is_active": False, "reason": "Revertir prueba"})
    assert response.status_code == 503
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(Material)) == 1
        assert db.get(Material, UUID(existing["id"])).is_active is True
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation.like("materials.%"))) == 1


@pytest.mark.parametrize("values", [
    {"sku": "minusculas"}, {"unit": "l"}, {"name": " "}, {"name": "\t"}, {"name": " No recortado"},
])
def test_database_rejects_invalid_material(engine, values):
    with engine.begin() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(text("INSERT INTO materials (id, sku, name, unit) VALUES (:id, :sku, :name, :unit)"),
                               {"id": uuid4(), **MATERIAL, **values})


def test_concurrent_duplicate_creates_one_material_and_audit(system):
    headers = system.headers()
    barrier = Barrier(2)

    def submit(_):
        barrier.wait(timeout=5)
        return system.client.post("/materials", headers=headers, json=MATERIAL).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [201, 409]
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(Material)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "materials.create")) == 1


def test_concurrent_updates_have_continuous_audit(system):
    headers = system.headers()
    material_id = create(system, headers).json()["id"]
    barrier = Barrier(2)

    def submit(name):
        barrier.wait(timeout=5)
        return system.client.patch(f"/materials/{material_id}", headers=headers,
                                  json={"name": name, "reason": "Edición concurrente"}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(submit, ["Nombre uno", "Nombre dos"])) == [200, 200]
    with Session(system.engine) as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.operation == "materials.update")).all()
        assert len(events) == 2
        first = next(e for e in events if e.before["name"] == MATERIAL["name"])
        second = next(e for e in events if e is not first)
        assert second.before == first.after
        assert db.get(Material, UUID(material_id)).name == second.after["name"]


def test_admin_role_locked_during_catalogue_transaction(system):
    with Session(system.engine) as first, Session(system.engine) as second:
        actor = first.get(User, system.users["admin"])
        recheck_admin(first, actor, lock=True)
        second.execute(text("SET LOCAL lock_timeout = '100ms'"))
        with pytest.raises(DBAPIError) as error:
            second.execute(text("UPDATE users SET role = 'COM' WHERE id = :id"), {"id": actor.id})
        assert error.value.orig.sqlstate == "55P03"  # lock_not_available
        second.rollback()
        first.commit()
        second.execute(text("UPDATE users SET role = 'COM' WHERE id = :id"), {"id": system.users["admin"]})
        second.commit()
        with pytest.raises(HTTPException) as denied:
            recheck_admin(first, actor, lock=True)
        assert denied.value.status_code == 403


def test_migration_preserves_existing_admin_and_audit(temporary_engine):
    # Esquema aislado con datos de Fase 1 antes de aplicar el catálogo.
    import secrets
    migrate(temporary_engine, "0002_identity")
    with Session(temporary_engine, expire_on_commit=False) as db:
        admin = bootstrap_admin(db, UserCreate(username="existing_admin", password=secrets.token_urlsafe(24), role=Role.ADM))
        admin_id, original_hash = admin.id, admin.password_hash
    migrate(temporary_engine)
    for revision, downgrade in [("0002_identity", True), ("head", False)]:
        migrate(temporary_engine, revision, downgrade=downgrade)
        with Session(temporary_engine) as db:
            admin = db.get(User, admin_id)
            assert admin.username == "existing_admin" and admin.password_hash == original_hash
            assert db.scalar(select(func.count()).select_from(AuditEvent)) == 1
