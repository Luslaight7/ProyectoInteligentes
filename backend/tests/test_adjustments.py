"""Ajustes reales en esquemas PostgreSQL aislados, nunca sobre datos de práctica."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adjustments import service
from app.adjustments.models import Adjustment
from app.models import AuditEvent
from conftest import migrate
from test_inventory import inventory, post, balance


@pytest.fixture
def counted(system, inventory):
    assert post(system, inventory, quantity="500").status_code == 201
    return inventory


def request_adjustment(system, counted, *, user="almacen", key=None, **changes):
    return system.client.post("/inventory/adjustments",
        headers={**system.headers(user), "Idempotency-Key": str(key or uuid4())},
        json={"material_id": counted[1], "counted_quantity": "480", "observed_version": 1,
              "unit": "pza", "reference": "CONTEO-001", "reason": "Conteo fisico de prueba", **changes})


def review(system, row, *, action="approve", user="admin", key=None):
    return system.client.post(f'/inventory/adjustments/{row["id"]}/{action}',
        headers={**system.headers(user), "Idempotency-Key": str(key or uuid4())},
        json={"reason": "Revision fisica documentada"})


@pytest.mark.parametrize("count,kind", [("480", "ajuste_salida"), ("520", "ajuste_entrada"), ("0", "ajuste_salida")])
def test_adjustment_approval_atomic_and_distinct_from_consumption(system, counted, count, kind):
    created = request_adjustment(system, counted, counted_quantity=count)
    assert created.status_code == 201, created.text
    assert balance(system, counted)["quantity"] == "500"
    key = uuid4()
    result = review(system, created.json(), key=key)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "Aprobada"
    assert result.json()["reviewed_at"] and result.json()["movement_id"]
    assert balance(system, counted)["quantity"] == count
    assert balance(system, counted)["version"] == 2
    movement = system.client.get('/inventory/movements/' + result.json()["movement_id"], headers=counted[0]).json()
    assert movement["kind"] == kind and movement["adjustment_id"] == created.json()["id"]
    assert review(system, created.json(), key=key).json() == result.json()
    assert balance(system, counted)["version"] == 2
    with Session(system.engine) as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == UUID(created.json()["id"]))).all()
        assert {e.operation for e in events} >= {"inventory.adjustment.requested", "inventory.adjustment.approve", "inventory.adjustment.movement"}


def test_self_review_and_rejection(system, counted):
    row = request_adjustment(system, counted, user="admin").json()
    assert review(system, row).status_code == 403
    assert review(system, row, action="reject").status_code == 403
    other = request_adjustment(system, counted).json()
    result = review(system, other, action="reject")
    assert result.status_code == 200 and result.json()["status"] == "Rechazada"
    assert result.json()["movement_id"] is None
    assert review(system, other).status_code == 409
    assert balance(system, counted)["quantity"] == "500"


@pytest.mark.parametrize("restore", [False, True])
def test_changed_stock_keeps_pending_audits_conflict_even_same_balance(system, counted, restore):
    row = request_adjustment(system, counted).json()
    assert post(system, counted, kind="salida", quantity="30").status_code == 201
    if restore:
        assert post(system, counted, quantity="30").status_code == 201
    key = uuid4()
    result = review(system, row, key=key)
    assert result.status_code == 409
    assert result.json()["status"] == "Pendiente"
    assert review(system, row, key=key).json() == result.json()
    current = system.client.get('/inventory/adjustments/' + row["id"], headers=counted[0]).json()
    assert current["status"] == "Pendiente" and current["movement_id"] is None
    assert balance(system, counted)["quantity"] == ("500" if restore else "470")
    with Session(system.engine) as db:
        event = db.scalars(select(AuditEvent).where(AuditEvent.operation == "inventory.adjustment.conflict")).one()
        assert event.after["conflict"] and event.before["status"] == "Pendiente"
    assert review(system, row, action="reject").status_code == 200


@pytest.mark.parametrize("user", ["compras", "produccion", "almacen"])
def test_roles(system, counted, user):
    result = request_adjustment(system, counted, user=user)
    assert result.status_code == (201 if user == "almacen" else 403)
    row = request_adjustment(system, counted).json()
    assert review(system, row, user=user).status_code == 403
    assert review(system, row, user=user, action="reject").status_code == 403
    assert system.client.get("/inventory/adjustments", headers=system.headers(user)).status_code == 200


@pytest.mark.parametrize("changes,code", [
    ({"counted_quantity": "-1"}, 422), ({"counted_quantity": "1.2"}, 422),
    ({"counted_quantity": "1.0001"}, 422), ({"counted_quantity": 1.5}, 422),
    ({"counted_quantity": "NaN"}, 422), ({"counted_quantity": "500"}, 422),
    ({"unit": "kg"}, 422), ({"observed_version": 0}, 409),
    ({"status": "Aprobada"}, 422), ({"observed_version": True}, 422),
])
def test_invalid_or_stale_count(system, counted, changes, code):
    assert request_adjustment(system, counted, **changes).status_code == code
    assert balance(system, counted)["quantity"] == "500"


def test_create_replay_does_not_depend_on_later_status(system, counted):
    key = uuid4()
    first = request_adjustment(system, counted, key=key)
    assert first.status_code == 201
    assert review(system, first.json()).status_code == 200
    second = request_adjustment(system, counted, key=key)
    assert second.status_code == 200 and second.json() == first.json()
    assert request_adjustment(system, counted, key=key, counted_quantity="470").status_code == 409


def test_concurrent_approval_one_effect(system, counted):
    row = request_adjustment(system, counted).json()
    headers = system.headers()
    barrier = Barrier(2)
    def run():
        barrier.wait(timeout=10)
        return system.client.post(f'/inventory/adjustments/{row["id"]}/approve',
            headers={**headers, "Idempotency-Key": str(uuid4())}, json={"reason": "Revision concurrente"})
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: run(), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert balance(system, counted)["quantity"] == "480" and balance(system, counted)["version"] == 2


def test_audit_failure_rolls_back_movement_and_resolution(system, counted, monkeypatch):
    row = request_adjustment(system, counted).json()
    def fail(*args, **kwargs):
        raise RuntimeError("Simulated late audit failure")
    monkeypatch.setattr(service, "audit", fail)
    assert review(system, row).status_code == 500
    assert balance(system, counted)["quantity"] == "500"
    with Session(system.engine) as db:
        assert db.get(Adjustment, UUID(row["id"])).status == "Pendiente"


def test_sql_cannot_bypass_self_approval_or_mutate_request(system, counted):
    row = request_adjustment(system, counted, user="admin").json()
    with system.engine.connect() as db:
        for sql in [
            "UPDATE stock_adjustments SET counted_quantity=490 WHERE id=:id",
            "UPDATE stock_adjustments SET status='Aprobada', reviewer_id=requester_id, review_reason='Intento directo', decision_key=:key WHERE id=:id",
            "DELETE FROM stock_adjustments WHERE id=:id",
            "TRUNCATE stock_adjustments CASCADE",
        ]:
            with pytest.raises(IntegrityError):
                db.execute(text(sql), {"id": row["id"], "key": str(uuid4())})
            db.rollback()
    assert balance(system, counted)["quantity"] == "500"


def test_cannot_inject_adjustment_as_ordinary_movement(system, counted):
    assert post(system, counted, kind="ajuste_salida").status_code == 422
    row = request_adjustment(system, counted).json()
    with system.engine.connect() as db:
        with pytest.raises(IntegrityError):
            db.execute(text("""INSERT INTO stock_movements
                (id, material_id, kind, quantity, unit, reference, reason, actor_id, idempotency_key, adjustment_id)
                VALUES (:id,:material,'ajuste_salida',20,'pza','TEST','Intento directo',:actor,:key,:adjustment)"""),
                {"id": str(uuid4()), "material": counted[1], "actor": system.users["admin"], "key": str(uuid4()), "adjustment": row["id"]})
        db.rollback()
    assert balance(system, counted)["quantity"] == "500"


def test_no_session_and_inactive_material(system, counted):
    assert system.client.get("/inventory/adjustments").status_code == 401
    row = request_adjustment(system, counted).json()
    assert system.client.patch('/materials/' + counted[1], headers=counted[0],
        json={"is_active": False, "reason": "Inactivo temporal"}).status_code == 200
    assert review(system, row).status_code == 409
    assert balance(system, counted)["quantity"] == "500"


def test_migration_round_trip_empty_schema(temporary_engine):
    migrate(temporary_engine)
    migrate(temporary_engine, "0005_purchasing", downgrade=True)
    migrate(temporary_engine)
