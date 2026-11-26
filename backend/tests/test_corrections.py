"""Correcciones de recepción: original inmutable, compensación y doble intervención."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts import new_user
from app.inventory.models import StockMovement
from app.models import AuditEvent, Role
from app.purchasing.models import GoodsReceipt, OrderReopening, PurchaseLine, ReceiptCorrection
from app.purchasing import corrections as correction_service
from app.schemas import UserCreate
from test_inventory import post
from test_purchasing import activate, call, purchase, receive, stock


def request(system, receipt_id, quantity, *, name="almacen", key=None):
    return call(system, f"/receipts/{receipt_id}/corrections",
                {"corrected_quantity": quantity, "reason": "Cantidad fisica capturada incorrectamente"},
                name=name, key=key)


def decide(system, correction_id, *, action="approve", name="admin", key=None):
    return call(system, f"/receipt-corrections/{correction_id}/{action}",
                {"reason": "Revision independiente de documentos"}, name=name, key=key)


@pytest.fixture
def partial(system, purchase):
    activate(system, purchase)
    result = receive(system, purchase, "200")
    assert result.status_code == 201
    return purchase, result.json()


@pytest.fixture
def closed(system, partial):
    purchase, received = partial
    line = purchase["order"]["lines"][0]
    result = call(system, f'/purchase-orders/{purchase["order"]["id"]}/lines/{line["id"]}/cancellations',
                  {"quantity": "300", "reason": "Cancelar saldo externo"}, name="compras")
    assert result.status_code == 200
    return purchase, received, result.json()


def reopen(system, purchase):
    return call(system, f'/purchase-orders/{purchase["order"]["id"]}/reopen-for-correction',
                {"reason": "Revisar recepción de pedido cerrado"})


def test_closed_order_requires_reopening_then_correction_compensates(system, closed):
    purchase, received, _ = closed
    receipt = received["receipt"]
    assert request(system, receipt["id"], "180").status_code == 409
    opened = reopen(system, purchase)
    assert opened.status_code == 201 and stock(system, purchase) == (200, 1)
    created = request(system, receipt["id"], "180")
    assert created.status_code == 201 and created.json()["status"] == "Pendiente"
    assert stock(system, purchase) == (200, 1)
    approved = decide(system, created.json()["id"])
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "Aprobada"
    assert stock(system, purchase) == (180, 2)
    order = system.client.get(f'/purchase-orders/{purchase["order"]["id"]}', headers=system.headers()).json()
    line = order["lines"][0]
    assert line["received_quantity"] == "180" and line["cancelled_quantity"] == "300"
    assert line["pending_quantity"] == "20" and order["status"] == "Parcialmente recibido"
    with Session(system.engine) as db:
        original = db.get(GoodsReceipt, UUID(receipt["id"]))
        movement = db.get(StockMovement, UUID(approved.json()["movement_id"]))
        reopening = db.get(OrderReopening, UUID(opened.json()["reopening"]["id"]))
        assert original.quantity == 200
        assert movement.kind.value == "correccion_salida" and movement.quantity == 20
        assert movement.correction_id == UUID(created.json()["id"])
        assert reopening.closed_at is not None


@pytest.mark.parametrize("corrected,kind,expected", [("180", "correccion_salida", (180, 2)), ("220", "correccion_entrada", (220, 2))])
def test_open_partial_correction_needs_no_reopening(system, partial, corrected, kind, expected):
    purchase, received = partial
    created = request(system, received["receipt"]["id"], corrected)
    assert created.status_code == 201 and created.json()["reopening_id"] is None
    approved = decide(system, created.json()["id"])
    assert approved.status_code == 200 and stock(system, purchase) == expected
    movement = system.client.get('/inventory/movements/' + approved.json()["movement_id"], headers=system.headers()).json()
    assert movement["kind"] == kind


def test_self_approval_denied_but_second_admin_can_approve(system, partial):
    with Session(system.engine, expire_on_commit=False) as db:
        user = new_user(db, UserCreate(username="admin2", password=system.password, role=Role.ADM)); db.commit()
        system.users["admin2"] = user.id
    receipt_id = partial[1]["receipt"]["id"]
    created = request(system, receipt_id, "180", name="admin")
    assert created.status_code == 201
    assert decide(system, created.json()["id"], name="admin").status_code == 403
    assert decide(system, created.json()["id"], name="admin2").status_code == 200
    assert stock(system, partial[0]) == (180, 2)


def test_insufficient_stock_keeps_pending_and_audits_conflict(system, partial):
    purchase, received = partial
    inventory = (system.headers(), purchase["material"]["id"])
    assert post(system, inventory, kind="salida", quantity="195", unit="kg").status_code == 201
    created = request(system, received["receipt"]["id"], "180")
    key = uuid4()
    result = decide(system, created.json()["id"], key=key)
    assert result.status_code == 409 and result.json()["status"] == "Pendiente"
    assert decide(system, created.json()["id"], key=key).json() == result.json()
    current = system.client.get('/receipt-corrections/' + created.json()["id"], headers=system.headers()).json()
    assert current["status"] == "Pendiente" and current["movement_id"] is None
    assert stock(system, purchase) == (5, 2)
    with Session(system.engine) as db:
        event = db.scalars(select(AuditEvent).where(AuditEvent.operation == "purchasing.correction.conflict")).one()
        assert event.after["conflict"]


def test_rejection_has_no_effect_and_consumes_reopening(system, closed):
    purchase, received, _ = closed
    opened = reopen(system, purchase).json()["reopening"]
    created = request(system, received["receipt"]["id"], "180").json()
    result = decide(system, created["id"], action="reject")
    assert result.status_code == 200 and result.json()["status"] == "Rechazada"
    assert stock(system, purchase) == (200, 1)
    with Session(system.engine) as db:
        assert db.get(OrderReopening, UUID(opened["id"])).closed_at is not None


@pytest.mark.parametrize("name", ["compras", "produccion"])
def test_unauthorized_roles_cannot_request_or_resolve(system, partial, name):
    receipt_id = partial[1]["receipt"]["id"]
    assert request(system, receipt_id, "180", name=name).status_code == 403
    created = request(system, receipt_id, "180").json()
    assert decide(system, created["id"], name=name).status_code == 403


@pytest.mark.parametrize("quantity", ["200", "-1", "1.0001", 1.2, True])
def test_invalid_correction_quantity(system, partial, quantity):
    response = request(system, partial[1]["receipt"]["id"], quantity)
    assert response.status_code == 422
    assert stock(system, partial[0]) == (200, 1)


def test_request_and_approval_retries_apply_once(system, partial):
    receipt_id = partial[1]["receipt"]["id"]
    create_key, approve_key = uuid4(), uuid4()
    first = request(system, receipt_id, "180", key=create_key)
    assert request(system, receipt_id, "180", key=create_key).json() == first.json()
    approved = decide(system, first.json()["id"], key=approve_key)
    assert decide(system, first.json()["id"], key=approve_key).json() == approved.json()
    assert stock(system, partial[0]) == (180, 2)


def test_sql_cannot_mutate_or_inject_correction_movement(system, partial):
    row = request(system, partial[1]["receipt"]["id"], "180").json()
    with system.engine.connect() as connection:
        for sql in ["UPDATE receipt_corrections SET corrected_quantity=170 WHERE id=:id",
                    "DELETE FROM receipt_corrections WHERE id=:id",
                    "TRUNCATE receipt_corrections CASCADE"]:
            with pytest.raises(IntegrityError): connection.execute(text(sql), {"id": row["id"]})
            connection.rollback()
        with pytest.raises(IntegrityError):
            connection.execute(text("""INSERT INTO stock_movements
              (id,material_id,kind,quantity,unit,reference,reason,actor_id,idempotency_key,correction_id)
              VALUES(:id,:material,'correccion_salida',20,'kg','SQL','Intento directo',:actor,:key,:correction)"""),
              {"id": uuid4(), "material": partial[0]["material"]["id"], "actor": system.users["admin"],
               "key": uuid4(), "correction": row["id"]})
        connection.rollback()


def test_original_receipt_and_correction_are_queryable(system, partial):
    receipt_id = partial[1]["receipt"]["id"]
    created = request(system, receipt_id, "180").json()
    rows = system.client.get(f'/receipts/{receipt_id}/corrections', headers=system.headers("compras")).json()
    assert [r["id"] for r in rows] == [created["id"]]
    assert system.client.get('/receipt-corrections/' + created["id"], headers=system.headers("produccion")).status_code == 403


def test_concurrent_approval_has_one_effect(system, partial):
    created = request(system, partial[1]["receipt"]["id"], "180").json()
    headers = system.headers()
    barrier = Barrier(2)
    def run():
        barrier.wait(timeout=10)
        return system.client.post(f'/receipt-corrections/{created["id"]}/approve',
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"reason": "Revision concurrente independiente"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert stock(system, partial[0]) == (180, 2)


def test_audit_failure_rolls_back_correction(system, partial, monkeypatch):
    created = request(system, partial[1]["receipt"]["id"], "180").json()
    def fail(*args, **kwargs):
        raise RuntimeError("Simulated late audit failure")
    monkeypatch.setattr(correction_service, "audit", fail)
    assert decide(system, created["id"]).status_code == 500
    assert stock(system, partial[0]) == (200, 1)
    with Session(system.engine) as db:
        row = db.get(ReceiptCorrection, UUID(created["id"]))
        assert row.status == "Pendiente" and row.movement_id is None


def test_second_correction_uses_current_net_quantity(system, partial):
    receipt_id = partial[1]["receipt"]["id"]
    first = request(system, receipt_id, "180").json()
    assert decide(system, first["id"]).status_code == 200
    second = request(system, receipt_id, "190")
    assert second.status_code == 201
    assert second.json()["expected_quantity"] == "180"
    approved = decide(system, second.json()["id"])
    assert approved.status_code == 200
    assert stock(system, partial[0]) == (190, 3)
