"""D19-D20: devolución física y reposición separada, sin reabrir pedidos."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.inventory.models import StockMovement
from app.purchasing import service
from app.purchasing.models import (GoodsReceipt, ReplacementAgreement,
    ReplacementReceipt, SupplierReturn)
from test_inventory import post
from test_purchasing import activate, call, purchase, receive, stock


@pytest.fixture
def delivered(system, purchase):
    activate(system, purchase)
    result = receive(system, purchase, "200")
    assert result.status_code == 201
    return purchase, result.json()


def make_return(system, delivered, quantity="50", *, name="almacen", key=None):
    receipt = delivered[1]["receipt"]
    return call(system, f'/receipts/{receipt["id"]}/returns',
        {"quantity": quantity, "unit": "kg", "reference": "DEV-001",
         "reason": "Devolución física confirmada al proveedor"}, name=name, key=key)


def make_replacement(system, return_id, quantity="50", *, name="compras", key=None):
    return call(system, f"/supplier-returns/{return_id}/replacements",
        {"quantity": quantity, "unit": "kg", "reference": "REP-001",
         "reason": "Reposición acordada fuera de la aplicación"}, name=name, key=key)


def receive_replacement(system, replacement_id, quantity="50", *, name="almacen", key=None):
    return call(system, f"/replacements/{replacement_id}/receipts",
        {"quantity": quantity, "unit": "kg", "reference": "REP-ENT-001",
         "reason": "Recepción física de la reposición"}, name=name, key=key)


def test_return_decreases_stock_but_preserves_order_and_receipt(system, delivered):
    purchase, received = delivered
    before = system.client.get(f'/purchase-orders/{purchase["order"]["id"]}', headers=system.headers()).json()
    result = make_return(system, delivered)
    assert result.status_code == 201, result.text
    assert stock(system, purchase) == (150, 2)
    after = system.client.get(f'/purchase-orders/{purchase["order"]["id"]}', headers=system.headers()).json()
    assert after == before
    with Session(system.engine) as db:
        original = db.get(GoodsReceipt, UUID(received["receipt"]["id"]))
        row = db.get(SupplierReturn, UUID(result.json()["id"]))
        movement = db.get(StockMovement, row.movement_id)
        assert original.quantity == 200
        assert movement.kind.value == "devolucion_proveedor" and movement.quantity == 50
        assert movement.supplier_return_id == row.id


@pytest.mark.parametrize("name,expected", [("admin", 201), ("almacen", 201), ("compras", 403), ("produccion", 403)])
def test_return_permissions(system, delivered, name, expected):
    assert make_return(system, delivered, "10", name=name).status_code == expected


def test_return_retry_and_insufficient_stock(system, delivered):
    key = uuid4()
    first = make_return(system, delivered, "20", key=key)
    second = make_return(system, delivered, "20", key=key)
    assert first.status_code == 201 and second.status_code == 200
    assert first.json() == second.json() and second.headers["Idempotency-Replayed"] == "true"
    assert stock(system, delivered[0]) == (180, 2)
    inventory = (system.headers(), delivered[0]["material"]["id"])
    assert post(system, inventory, kind="salida", quantity="175", unit="kg").status_code == 201
    assert make_return(system, delivered, "10").status_code == 409
    assert stock(system, delivered[0]) == (5, 3)


def test_concurrent_returns_cannot_exceed_received(system, delivered):
    headers = system.headers("almacen")
    receipt_id = delivered[1]["receipt"]["id"]
    barrier = Barrier(2)
    def run(index):
        barrier.wait(timeout=10)
        return system.client.post(f"/receipts/{receipt_id}/returns",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"quantity": "150", "unit": "kg", "reference": f"DEV-{index}",
                  "reason": "Devolución física concurrente"})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert stock(system, delivered[0]) == (50, 2)


def test_correction_cannot_reduce_receipt_below_already_returned(system, delivered):
    assert make_return(system, delivered, "50").status_code == 201
    receipt_id = delivered[1]["receipt"]["id"]
    response = call(system, f"/receipts/{receipt_id}/corrections",
        {"corrected_quantity": "40", "reason": "Corrección incompatible con devolución"},
        name="almacen")
    assert response.status_code == 409
    assert stock(system, delivered[0]) == (150, 2)


def test_replacement_registration_does_not_move_stock_and_is_separate(system, delivered):
    returned = make_return(system, delivered, "50").json()
    before = stock(system, delivered[0])
    replacement = make_replacement(system, returned["id"], "40")
    assert replacement.status_code == 201, replacement.text
    assert replacement.json()["received_quantity"] == "0"
    assert replacement.json()["pending_quantity"] == "40"
    assert stock(system, delivered[0]) == before
    order = system.client.get(f'/purchase-orders/{delivered[0]["order"]["id"]}', headers=system.headers()).json()
    assert order["lines"][0]["received_quantity"] == "200"


@pytest.mark.parametrize("name,expected", [("admin", 201), ("compras", 201), ("almacen", 403), ("produccion", 403)])
def test_replacement_registration_permissions(system, delivered, name, expected):
    returned = make_return(system, delivered, "10").json()
    assert make_replacement(system, returned["id"], "10", name=name).status_code == expected


def test_replacement_cannot_exceed_return(system, delivered):
    returned = make_return(system, delivered, "50").json()
    assert make_replacement(system, returned["id"], "30").status_code == 201
    assert make_replacement(system, returned["id"], "21").status_code == 409
    assert stock(system, delivered[0]) == (150, 2)


@pytest.mark.parametrize("name,expected", [("admin", 201), ("almacen", 201), ("compras", 403), ("produccion", 403)])
def test_replacement_receipt_permissions(system, delivered, name, expected):
    returned = make_return(system, delivered, "20").json()
    replacement = make_replacement(system, returned["id"], "20").json()
    assert receive_replacement(system, replacement["id"], "10", name=name).status_code == expected


def test_partial_replacement_receipt_and_retry(system, delivered):
    returned = make_return(system, delivered, "50").json()
    replacement = make_replacement(system, returned["id"], "50").json()
    key = uuid4()
    first = receive_replacement(system, replacement["id"], "20", key=key)
    replay = receive_replacement(system, replacement["id"], "20", key=key)
    assert first.status_code == 201 and replay.status_code == 200
    assert first.json() == replay.json()
    assert first.json()["replacement"]["pending_quantity"] == "30"
    assert stock(system, delivered[0]) == (170, 3)
    second = receive_replacement(system, replacement["id"], "30")
    assert second.status_code == 201 and second.json()["replacement"]["pending_quantity"] == "0"
    assert receive_replacement(system, replacement["id"], "1").status_code == 409
    assert stock(system, delivered[0]) == (200, 4)
    with Session(system.engine) as db:
        row = db.get(ReplacementReceipt, UUID(first.json()["receipt"]["id"]))
        movement = db.get(StockMovement, row.movement_id)
        assert movement.kind.value == "reposicion_proveedor"
        assert movement.replacement_receipt_id == row.id


def test_queries_and_sql_history_protection(system, delivered):
    returned = make_return(system, delivered, "20").json()
    replacement = make_replacement(system, returned["id"], "20").json()
    received = receive_replacement(system, replacement["id"], "10").json()["receipt"]
    headers = system.headers("compras")
    assert system.client.get(f'/receipts/{returned["receipt_id"]}/returns', headers=headers).json()[0]["id"] == returned["id"]
    assert system.client.get(f'/supplier-returns/{returned["id"]}/replacements', headers=headers).json()[0]["id"] == replacement["id"]
    assert system.client.get(f'/replacements/{replacement["id"]}/receipts', headers=headers).json()[0]["id"] == received["id"]
    with system.engine.connect() as connection:
        for sql, identifier in [
            ("UPDATE supplier_returns SET quantity=1 WHERE id=:id", returned["id"]),
            ("DELETE FROM replacement_agreements WHERE id=:id", replacement["id"]),
            ("UPDATE replacement_receipts SET quantity=1 WHERE id=:id", received["id"]),
        ]:
            with pytest.raises(IntegrityError): connection.execute(text(sql), {"id": identifier})
            connection.rollback()


def test_late_audit_failure_rolls_back_return(system, delivered, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Simulated late audit failure")
    monkeypatch.setattr(service, "audit", fail)
    assert make_return(system, delivered, "20").status_code == 500
    assert stock(system, delivered[0]) == (200, 1)
    with Session(system.engine) as db:
        assert db.scalars(select(SupplierReturn)).all() == []
