"""Compras manuales, partidas independientes y recepción con efecto atómico."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.inventory.models import StockBalance, StockMovement
from app.models import AuditEvent
from app.purchasing.models import GoodsReceipt, PurchaseEvent, PurchaseLine
from conftest import migrate


def call(system, path, data, *, key=None, name="admin", method="post", headers=None):
    return getattr(system.client, method)(path, json=data,
        headers={**(headers or system.headers(name)), "Idempotency-Key": str(key or uuid4())})


@pytest.fixture
def purchase(system):
    headers = system.headers()
    material = system.client.post("/materials", headers=headers,
        json={"sku": "COBRE", "name": "Cobre para tablero", "unit": "kg"})
    assert material.status_code == 201
    supplier = call(system, "/suppliers", {"code": "PROV-01", "name": "Proveedor ficticio"}, name="compras")
    assert supplier.status_code == 201, supplier.text
    data = {"external_reference": "EXT-001", "supplier_id": supplier.json()["id"], "ordered_on": "2020-01-01",
            "lines": [{"material_id": material.json()["id"], "unit": "kg", "ordered_quantity": "500", "expected_on": "2020-01-10"}],
            "reason": "Registro de pedido externo"}
    order = call(system, "/purchase-orders", data, name="compras")
    assert order.status_code == 201, order.text
    return {"supplier": supplier.json(), "material": material.json(), "order": order.json(), "data": data}


def activate(system, purchase):
    response = call(system, f'/purchase-orders/{purchase["order"]["id"]}/activate',
                    {"reason": "Confirmación externa"}, name="compras")
    assert response.status_code == 200, response.text
    return response


def receive(system, purchase, quantity="200", **kwargs):
    return call(system, f'/purchase-orders/{purchase["order"]["id"]}/receipts',
        {"line_id": purchase["order"]["lines"][0]["id"], "quantity": quantity, "unit": "kg",
         "reference": "ENTREGA-001", "reason": "Recepción física confirmada"}, name=kwargs.pop("name", "almacen"), **kwargs)


def stock(system, purchase):
    with Session(system.engine) as db:
        item = db.get(StockBalance, UUID(purchase["material"]["id"]))
        return item.quantity, item.version


def test_order_does_not_increase_stock_and_partial_receipt_does(system, purchase):
    assert purchase["order"]["status"] == "Registrado"
    assert stock(system, purchase) == (0, 0)
    assert receive(system, purchase).status_code == 409
    assert activate(system, purchase).json()["status"] == "Pendiente"
    assert stock(system, purchase) == (0, 0)
    response = receive(system, purchase)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["order"]["status"] == "Parcialmente recibido"
    assert data["order"]["lines"][0]["pending_quantity"] == "300"
    assert data["order"]["lines"][0]["completed_delivery_at"] is None
    assert stock(system, purchase) == (200, 1)
    assert receive(system, purchase, "301").status_code == 409
    assert stock(system, purchase) == (200, 1)
    with Session(system.engine) as db:
        receipt = db.get(GoodsReceipt, UUID(data["receipt"]["id"]))
        movement = db.get(StockMovement, receipt.movement_id)
        assert movement.quantity == receipt.quantity == 200
        assert receipt.received_at == movement.occurred_at
        events = db.scalars(select(AuditEvent).where(AuditEvent.correlation_id == response.headers["X-Request-ID"])).all()
        assert {e.operation for e in events} == {"orders.receive", "inventory.receipt.created"}
        assert all(e.actor_id == system.users["almacen"] for e in events)


def test_amend_then_cancel_pending_without_double_subtraction(system, purchase):
    activate(system, purchase)
    assert receive(system, purchase).status_code == 201
    path = f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}'
    assert call(system, path, {"ordered_quantity": "199", "reason": "Reducir por debajo de recibido"},
                method="patch", name="compras").status_code == 409
    changed = call(system, path, {"ordered_quantity": "350", "reason": "Cambio confirmado externamente"}, method="patch", name="compras")
    assert changed.status_code == 200
    assert changed.json()["lines"][0]["pending_quantity"] == "150"
    cancelled = call(system, path + "/cancellations", {"quantity": "150", "reason": "Cancelar saldo externo"}, name="compras")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "Cerrado con saldo cancelado"
    line = cancelled.json()["lines"][0]
    assert (line["ordered_quantity"], line["received_quantity"], line["cancelled_quantity"], line["pending_quantity"]) == ("350", "200", "150", "0")
    assert line["completed_delivery_at"] is None
    assert stock(system, purchase) == (200, 1)
    assert receive(system, purchase, "1").status_code == 409
    assert call(system, path, {"ordered_quantity": "500", "reason": "Reabrir sin revisión"}, method="patch").status_code == 409


def test_cancelled_quantity_not_erased_by_amendment(system, purchase):
    path = f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}'
    assert call(system, path + "/cancellations", {"quantity": "100", "reason": "Cancelación parcial"}).status_code == 200
    response = call(system, path, {"ordered_quantity": "450", "reason": "Cambiar cantidad vigente"}, method="patch")
    assert response.status_code == 200
    assert response.json()["lines"][0]["pending_quantity"] == "350"
    assert call(system, path, {"ordered_quantity": "50", "reason": "Perder cancelación anterior"}, method="patch").status_code == 409
    assert stock(system, purchase) == (0, 0)


@pytest.mark.parametrize("name", ["admin", "compras", "almacen", "produccion"])
def test_roles_for_supplier_order_and_receipt(system, purchase, name):
    activate(system, purchase)
    headers = system.headers(name)
    for path in ["/suppliers", "/purchase-orders", f'/purchase-orders/{purchase["order"]["id"]}',
                 f'/purchase-orders/{purchase["order"]["id"]}/receipts']:
        assert system.client.get(path, headers=headers).status_code == (403 if name == "produccion" else 200)
    created = call(system, "/suppliers", {"code": "OTRO", "name": "Proveedor adicional"}, headers=headers)
    assert created.status_code == (201 if name in ("admin", "compras") else 403)
    renamed = call(system, f'/suppliers/{purchase["supplier"]["id"]}', {"name": "Nombre actualizado", "reason": "Cambio de razón social"},
                   method="patch", headers=headers)
    assert renamed.status_code == (200 if name in ("admin", "compras") else 403)
    new_order = call(system, "/purchase-orders", {**purchase["data"], "external_reference": "EXT-002"}, headers=headers)
    assert new_order.status_code == (201 if name in ("admin", "compras") else 403)
    receipt = receive(system, purchase, "1", headers=headers)
    assert receipt.status_code == (201 if name in ("admin", "almacen") else 403)
    path = f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}'
    for method, suffix, data in [("patch", "", {"ordered_quantity": "490", "reason": "Cambio externo"}),
                                 ("post", "/cancellations", {"quantity": "10", "reason": "Cancelar saldo"})]:
        assert call(system, path + suffix, data, headers=headers, method=method).status_code == (200 if name in ("admin", "compras") else 403)


def test_receipt_retries_and_immutable_history(system, purchase):
    activate(system, purchase)
    key = uuid4()
    first = receive(system, purchase, key=key)
    assert first.status_code == 201
    second = receive(system, purchase, key=key)
    assert second.status_code == 200 and second.json() == first.json()
    assert second.headers["Idempotency-Replayed"] == "true"
    assert receive(system, purchase, "199", key=key).status_code == 409
    assert stock(system, purchase) == (200, 1)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(GoodsReceipt)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(AuditEvent.operation == "purchasing.replayed")) == 1
    for statement in ["UPDATE goods_receipts SET quantity = 1", "DELETE FROM goods_receipts", "TRUNCATE goods_receipts",
                      "UPDATE purchase_events SET operation = 'fake'", "DELETE FROM purchase_order_lines",
                      "UPDATE purchase_order_lines SET received_quantity = 0"]:
        with system.engine.connect() as connection:
            # Una tabla histórica puede rechazar el cambio por su propio trigger
            # o por una referencia histórica posterior (por ejemplo, una
            # corrección de recepción). Ambos son bloqueos válidos de SQLAlchemy.
            with pytest.raises(SQLAlchemyError):
                connection.execute(text(statement))
            connection.rollback()


def test_full_delivery_uses_last_receipt_and_closed_order_stays_closed(system, purchase):
    activate(system, purchase)
    assert receive(system, purchase, "200").status_code == 201
    second = receive(system, purchase, "300")
    assert second.status_code == 201
    assert second.json()["order"]["status"] == "Recibido"
    line = second.json()["order"]["lines"][0]
    assert line["completed_delivery_at"] == second.json()["receipt"]["received_at"]
    assert line["pending_quantity"] == "0"
    assert receive(system, purchase, "1").status_code == 409
    assert stock(system, purchase) == (500, 2)


def test_multiple_lines_and_unknown_or_overdue_date(system, purchase):
    # Se permite el mismo material en dos partidas con fechas diferentes.
    data = {**purchase["data"], "external_reference": "MULTI", "lines": [
        {**purchase["data"]["lines"][0], "ordered_quantity": "10"},
        {**purchase["data"]["lines"][0], "ordered_quantity": "20", "expected_on": None}]}
    response = call(system, "/purchase-orders", data)
    assert response.status_code == 201
    order_id = response.json()["id"]
    active = call(system, f"/purchase-orders/{order_id}/activate", {"reason": "Confirmado"}).json()
    assert active["is_overdue"] is True
    assert all(line["reliable_expected_on"] is None for line in active["lines"])
    line = next(line for line in active["lines"] if line["ordered_quantity"] == "10")
    receipt = call(system, f"/purchase-orders/{order_id}/receipts", {"line_id": line["id"], "quantity": "10",
        "unit": "kg", "reference": "ENTREGA", "reason": "Primera partida"}, name="almacen")
    assert receipt.status_code == 201
    assert receipt.json()["order"]["status"] == "Parcialmente recibido"
    other = next(line for line in active["lines"] if line["ordered_quantity"] == "20")
    amended = call(system, f'/purchase-orders/{order_id}/lines/{other["id"]}',
        {"expected_on": "2099-01-01", "reason": "Nueva fecha fiable"}, method="patch")
    assert amended.status_code == 200
    current_other = next(line for line in amended.json()["lines"] if line["id"] == other["id"])
    assert current_other["reliable_expected_on"] == "2099-01-01"
    assert stock(system, purchase) == (10, 1)


@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_receipts_cannot_duplicate_or_over_receive(system, purchase, same_key):
    activate(system, purchase)
    barrier, key = Barrier(2), uuid4()
    headers = system.headers("almacen")
    def submit(_):
        barrier.wait(timeout=5)
        return receive(system, purchase, "300", headers=headers, key=key if same_key else uuid4()).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(submit, range(2)))
    assert sorted(codes) == ([200, 201] if same_key else [201, 409])
    assert stock(system, purchase) == (300, 1)


def test_receipt_races_cancellation_without_partial_effect(system, purchase):
    activate(system, purchase)
    barrier = Barrier(2)
    warehouse, buyer = system.headers("almacen"), system.headers("compras")
    def submit(action):
        barrier.wait(timeout=5)
        if action == "receive":
            return receive(system, purchase, "500", headers=warehouse).status_code
        return call(system, f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}/cancellations',
                    {"quantity": "500", "reason": "Cancelación completa"}, headers=buyer).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(submit, ["receive", "cancel"]))
    assert codes in ([201, 409], [409, 200])
    assert stock(system, purchase) in ((0, 0), (500, 1))


def test_receipt_audit_failure_rolls_back_all_and_allows_retry(system, purchase, monkeypatch):
    import app.purchasing.service as service
    activate(system, purchase)
    key = uuid4()
    original = service.audit
    def failed(*args, **kwargs):
        if args[2] == "orders.receive":
            raise SQLAlchemyError("Failure after receipt trigger and inventory audit")
        return original(*args, **kwargs)
    monkeypatch.setattr(service, "audit", failed)
    assert receive(system, purchase, key=key).status_code == 503
    assert stock(system, purchase) == (0, 0)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(GoodsReceipt)) == 0
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0
        assert db.get(PurchaseLine, UUID(purchase["order"]["lines"][0]["id"])).received_quantity == 0
        assert db.get(PurchaseEvent, key) is None
    monkeypatch.setattr(service, "audit", original)
    assert receive(system, purchase, key=key).status_code == 201


def test_cancelled_order_cannot_reactivate(system, purchase):
    response = call(system, f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}/cancellations',
        {"quantity": "500", "reason": "Cancelación externa total"})
    assert response.status_code == 200 and response.json()["status"] == "Cancelado"
    assert call(system, f'/purchase-orders/{purchase["order"]["id"]}/activate', {"reason": "Intento de reapertura"}).status_code == 409
    assert stock(system, purchase) == (0, 0)


def test_supplier_history_and_inactivation(system, purchase):
    response = call(system, f'/suppliers/{purchase["supplier"]["id"]}',
        {"name": "Nuevo nombre", "is_active": False, "reason": "Actualizar proveedor"}, method="patch", name="compras")
    assert response.status_code == 200
    assert call(system, "/purchase-orders", {**purchase["data"], "external_reference": "NUEVO"}).status_code == 409
    activate(system, purchase)
    receipt = receive(system, purchase)
    assert receipt.status_code == 201
    assert receipt.json()["order"]["supplier_name"] == "Proveedor ficticio"
    assert system.client.delete(f'/suppliers/{purchase["supplier"]["id"]}', headers=system.headers()).status_code == 405


@pytest.mark.parametrize("change", [{"ordered_on": "9999-01-01"}, {"lines": []}, {"status": "Recibido"}])
def test_invalid_order_has_no_effect(system, purchase, change):
    assert call(system, "/purchase-orders", {**purchase["data"], "external_reference": "INVALID", **change}).status_code == 422
    assert stock(system, purchase) == (0, 0)


def test_order_unique_idempotent_and_patch_distinguishes_null(system, purchase):
    data = {**purchase["data"], "external_reference": "EXT-NEW"}
    key = uuid4()
    first = call(system, "/purchase-orders", data, key=key)
    assert first.status_code == 201
    assert call(system, "/purchase-orders", data, key=key).json() == first.json()
    assert call(system, "/purchase-orders", data).status_code == 409
    path = f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}'
    key = uuid4()
    data = {"ordered_quantity": "450", "reason": "Cambio externo"}
    assert call(system, path, data, key=key, method="patch").status_code == 200
    assert call(system, path, {**data, "expected_on": None}, key=key, method="patch").status_code == 409


def test_unauthenticated_and_cross_order_line_rejected(system, purchase):
    assert system.client.get("/purchase-orders").status_code == 401
    assert system.client.post("/purchase-orders", json=purchase["data"]).status_code == 401
    activate(system, purchase)
    response = call(system, f'/purchase-orders/{purchase["order"]["id"]}/receipts',
        {"line_id": str(uuid4()), "quantity": "1", "unit": "kg", "reference": "R", "reason": "No existe"})
    assert response.status_code == 404
    assert stock(system, purchase) == (0, 0)


def test_sql_cannot_receive_more_than_pending_or_wrong_role(system, purchase):
    activate(system, purchase)
    for quantity, actor in [("501", system.users["almacen"]), ("10", system.users["compras"]), ("1.0001", system.users["almacen"])]:
        with system.engine.connect() as connection:
            with pytest.raises(IntegrityError):
                connection.execute(text("""INSERT INTO goods_receipts
                    (id, line_id, quantity, unit, reference, reason, actor_id, idempotency_key)
                    VALUES (:id, :line, :quantity, 'kg', 'SQL', 'Prueba SQL', :actor, :key)"""),
                    {"id": uuid4(), "line": UUID(purchase["order"]["lines"][0]["id"]),
                     "quantity": Decimal(quantity), "actor": actor, "key": uuid4()})
            connection.rollback()
    assert stock(system, purchase) == (0, 0)


def test_migration_preserves_existing_stock(temporary_engine):
    migrate(temporary_engine, "0004_inventory")
    material_id, actor_id, movement_id = uuid4(), uuid4(), uuid4()
    with temporary_engine.begin() as connection:
        connection.execute(text("INSERT INTO materials (id, sku, name, unit) VALUES (:id, 'PREVIO', 'Material previo', 'pza')"), {"id": material_id})
        connection.execute(text("INSERT INTO users (id, username, password_hash, role) VALUES (:id, 'previo_admin', 'test-no-login-hash', 'ADM')"), {"id": actor_id})
        connection.execute(text("""INSERT INTO stock_movements (id, material_id, kind, quantity, unit, reference, reason, actor_id, idempotency_key)
            VALUES (:id, :material, 'entrada', 170, 'pza', 'PREVIO', 'Saldo de prueba previo', :actor, :key)"""),
            {"id": movement_id, "material": material_id, "actor": actor_id, "key": uuid4()})
    migrate(temporary_engine)
    with Session(temporary_engine) as db:
        assert db.get(StockBalance, material_id).version == 1
        assert db.get(StockBalance, material_id).quantity == 170
        assert db.get(StockMovement, movement_id).quantity == 170
    migrate(temporary_engine, "0004_inventory", downgrade=True)
    # El modelo Python representa HEAD y ya incluye adjustment_id. En 0004 esa
    # columna aún no existe, por lo que comprobamos el esquema histórico con SQL.
    with temporary_engine.connect() as connection:
        assert connection.scalar(text("SELECT quantity FROM stock_balances WHERE material_id=:id"), {"id": material_id}) == 170
        assert connection.scalar(text("SELECT quantity FROM stock_movements WHERE id=:id"), {"id": movement_id}) == 170


def test_heterogeneous_lines_do_not_mix_units_or_finish_early(system, purchase):
    piece = system.client.post("/materials", headers=system.headers(),
        json={"sku": "TORNILLO", "name": "Tornillo", "unit": "pza"}).json()
    data = {**purchase["data"], "external_reference": "MIXTO", "lines": [
        {**purchase["data"]["lines"][0], "ordered_quantity": "10"},
        {"material_id": piece["id"], "ordered_quantity": "20", "unit": "pza"}]}
    order = call(system, "/purchase-orders", data).json()
    assert call(system, f'/purchase-orders/{order["id"]}/activate', {"reason": "Confirmado"}).status_code == 200
    line = next(line for line in order["lines"] if line["unit"] == "kg")
    response = call(system, f'/purchase-orders/{order["id"]}/receipts',
        {"line_id": line["id"], "quantity": "10", "unit": "kg", "reference": "KG", "reason": "Entrega de cobre"})
    assert response.status_code == 201
    assert response.json()["order"]["status"] == "Parcialmente recibido"
    with Session(system.engine) as db:
        assert db.get(StockBalance, UUID(piece["id"])).quantity == 0
    assert stock(system, purchase) == (10, 1)


@pytest.mark.parametrize("change", [
    {"ordered_quantity": "0"}, {"ordered_quantity": "-1"}, {"ordered_quantity": "1.0001"},
    {"unit": "pza"}, {"material_id": "00000000-0000-0000-0000-000000000000"}, {"expected_on": "2019-01-01"},
])
def test_invalid_line_rolls_back_order_header(system, purchase, change):
    from app.purchasing.models import PurchaseOrder
    data = {**purchase["data"], "external_reference": "INVALID-LINE",
            "lines": [{**purchase["data"]["lines"][0], **change}]}
    response = call(system, "/purchase-orders", data)
    assert response.status_code in (404, 422)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(PurchaseOrder)) == 1
    assert stock(system, purchase) == (0, 0)


def test_cancellation_retry_only_cancels_once(system, purchase):
    path = f'/purchase-orders/{purchase["order"]["id"]}/lines/{purchase["order"]["lines"][0]["id"]}/cancellations'
    key = uuid4()
    data = {"quantity": "100", "reason": "Cancelar saldo externo"}
    first = call(system, path, data, key=key)
    second = call(system, path, data, key=key)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert second.json()["lines"][0]["cancelled_quantity"] == "100"
    assert second.headers["Idempotency-Replayed"] == "true"


def test_receipt_cannot_reuse_an_ordinary_movement_key(system, purchase):
    key = uuid4()
    response = call(system, "/inventory/movements", {"material_id": purchase["material"]["id"],
        "kind": "entrada", "quantity": "1", "unit": "kg", "reference": "ORDINARIA", "reason": "Entrada ordinaria"}, key=key)
    assert response.status_code == 201
    activate(system, purchase)
    assert receive(system, purchase, key=key).status_code == 409
    assert stock(system, purchase) == (1, 1)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(GoodsReceipt)) == 0
        assert db.get(PurchaseLine, UUID(purchase["order"]["lines"][0]["id"])).received_quantity == 0
