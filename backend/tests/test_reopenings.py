"""La reapertura solo abre revisión: no modifica pedido, recepción ni stock."""
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import AuditEvent
from app.purchasing.models import OrderReopening
from test_purchasing import activate, call, purchase, receive, stock


@pytest.fixture
def closed_order(system, purchase):
    activate(system, purchase)
    receipt = receive(system, purchase, "200")
    assert receipt.status_code == 201
    line = purchase["order"]["lines"][0]
    cancelled = call(system,
        f'/purchase-orders/{purchase["order"]["id"]}/lines/{line["id"]}/cancellations',
        {"quantity": "300", "reason": "Cerrar saldo pendiente"}, name="compras")
    assert cancelled.status_code == 200
    return purchase, receipt.json(), cancelled.json()


def reopen(system, purchase, *, name="admin", key=None):
    return call(system, f'/purchase-orders/{purchase["order"]["id"]}/reopen-for-correction',
                {"reason": "Revisar cantidad recibida documentada"}, name=name, key=key)


def test_admin_reopens_closed_order_without_changing_stock(system, closed_order):
    purchase, receipt, closed = closed_order
    before = stock(system, purchase)
    response = reopen(system, purchase)
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["order"]["status"] == closed["status"] == "Cerrado con saldo cancelado"
    assert result["order"]["lines"][0]["received_quantity"] == closed["lines"][0]["received_quantity"] == "200"
    assert result["order"]["lines"][0]["cancelled_quantity"] == closed["lines"][0]["cancelled_quantity"] == "300"
    assert result["reopening"]["order_id"] == purchase["order"]["id"]
    assert result["reopening"]["opened_by"] == str(system.users["admin"])
    assert result["reopening"]["closed_at"] is None
    assert stock(system, purchase) == before == (200, 1)
    current = system.client.get(f'/purchase-orders/{purchase["order"]["id"]}',
                                headers=system.headers()).json()
    assert current["status"] == "Cerrado con saldo cancelado"
    rows = system.client.get(f'/purchase-orders/{purchase["order"]["id"]}/reopenings',
                             headers=system.headers()).json()
    assert len(rows) == 1 and rows[0]["id"] == result["reopening"]["id"]
    assert rows[0]["reason"] == result["reopening"]["reason"]
    with Session(system.engine) as db:
        event = db.scalars(select(AuditEvent).where(
            AuditEvent.operation == "orders.reopen_for_correction")).one()
        assert event.entity_id == UUID(purchase["order"]["id"])


def test_reopening_is_idempotent_and_only_one_active(system, closed_order):
    purchase = closed_order[0]
    key = uuid4()
    first = reopen(system, purchase, key=key)
    second = reopen(system, purchase, key=key)
    assert first.status_code == 201 and second.status_code == 200
    assert second.json() == first.json()
    assert second.headers["Idempotency-Replayed"] == "true"
    assert reopen(system, purchase).status_code == 409
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(OrderReopening)) == 1
    assert stock(system, purchase) == (200, 1)


@pytest.mark.parametrize("name", ["compras", "almacen", "produccion"])
def test_only_admin_can_reopen(system, closed_order, name):
    purchase = closed_order[0]
    assert reopen(system, purchase, name=name).status_code == 403
    assert stock(system, purchase) == (200, 1)


def test_open_or_registered_order_cannot_reopen(system, purchase):
    assert reopen(system, purchase).status_code == 409
    activate(system, purchase)
    assert reopen(system, purchase).status_code == 409
    assert receive(system, purchase, "200").status_code == 201
    assert reopen(system, purchase).status_code == 409


def test_database_rejects_wrong_actor_and_mutation(system, closed_order):
    closed_purchase = closed_order[0]
    with system.engine.connect() as connection:
        statements = [("INSERT INTO purchase_order_reopenings (id,order_id,opened_by,reason) VALUES (:id,:order_id,:actor,'Intento SQL')",
             {"id": uuid4(), "order_id": closed_purchase["order"]["id"], "actor": system.users["compras"]})]
        for sql, values in statements:
            with pytest.raises(IntegrityError):
                connection.execute(text(sql), values)
            connection.rollback()
    row = reopen(system, closed_purchase).json()["reopening"]
    with system.engine.connect() as connection:
        for sql in ["UPDATE purchase_order_reopenings SET reason='Alterado' WHERE id=:id",
                    "DELETE FROM purchase_order_reopenings WHERE id=:id",
                    "TRUNCATE purchase_order_reopenings"]:
            # La inmutabilidad puede bloquear por trigger o por una referencia
            # histórica de corrección; ambos llegan como errores SQLAlchemy.
            with pytest.raises(SQLAlchemyError):
                connection.execute(text(sql), {"id": row["id"]})
            connection.rollback()


def test_no_session_and_production_cannot_read(system, closed_order):
    order_id = closed_order[0]["order"]["id"]
    assert system.client.get(f"/purchase-orders/{order_id}/reopenings").status_code == 401
    assert system.client.get(f"/purchase-orders/{order_id}/reopenings",
                             headers=system.headers("produccion")).status_code == 403
