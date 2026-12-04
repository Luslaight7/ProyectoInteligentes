"""F2-02: saldos exactos, libro inmutable, permisos y reintentos en PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.inventory.models import StockBalance, StockMovement
from app.materials.models import Material
from app.models import AuditEvent
from conftest import migrate


@pytest.fixture
def inventory(system):
    headers = system.headers()
    response = system.client.post("/materials", headers=headers,
        json={"sku": "TORNILLO-M6", "name": "Tornillo M6", "unit": "pza"})
    assert response.status_code == 201
    return headers, response.json()["id"]


def body(default_material_id, **changes):
    return {"material_id": default_material_id, "kind": "entrada", "quantity": "100", "unit": "pza",
            "reference": "PRACTICA-001", "reason": "Movimiento de prueba", **changes}


def post(system, inventory, *, key=None, headers=None, **changes):
    admin_headers, material_id = inventory
    return system.client.post("/inventory/movements",
        headers={**(headers or admin_headers), "Idempotency-Key": str(key or uuid4())},
        json=body(material_id, **changes))


def balance(system, inventory):
    headers, material_id = inventory
    response = system.client.get(f"/inventory/balances/{material_id}", headers=headers)
    assert response.status_code == 200
    return response.json()


def test_entry_exit_audit_and_zero_stock(system, inventory):
    assert balance(system, inventory)["quantity"] == "0"
    assert balance(system, inventory)["version"] == 0
    entry = post(system, inventory)
    assert entry.status_code == 201
    assert entry.headers["Idempotency-Replayed"] == "false"
    assert entry.json()["balance_before"] == "0" and entry.json()["balance_after"] == "100"
    withdrawal = post(system, inventory, kind="salida", quantity="100", reference="CONSUMO-001")
    assert withdrawal.status_code == 201
    current = balance(system, inventory)
    assert current["quantity"] == "0" and current["version"] == 2
    with Session(system.engine) as db:
        event = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == UUID(withdrawal.json()["id"]))).one()
        assert event.actor_id == system.users["admin"] and event.actor_role == "ADM"
        assert event.reason == "Movimiento de prueba" and event.occurred_at is not None
        assert event.correlation_id == withdrawal.headers["X-Request-ID"]
        assert event.before == {"quantity": "100", "version": 1}
        assert event.after["quantity"] == "0" and event.after["reference"] == "CONSUMO-001"


def test_insufficient_stock_has_no_partial_effect(system, inventory):
    assert post(system, inventory).status_code == 201
    response = post(system, inventory, kind="salida", quantity="150")
    assert response.status_code == 409
    assert balance(system, inventory)["quantity"] == "100"
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "inventory.movement.created")) == 1


@pytest.mark.parametrize("name", ["admin", "compras", "almacen", "produccion"])
def test_inventory_roles(system, inventory, name):
    movement = post(system, inventory)
    assert movement.status_code == 201
    headers = system.headers(name)
    for path in ["/inventory/balances", f"/inventory/balances/{inventory[1]}",
                 "/inventory/movements", f'/inventory/movements/{movement.json()["id"]}']:
        assert system.client.get(path, headers=headers).status_code == 200
    response = post(system, inventory, headers=headers, kind="salida", quantity="1")
    assert response.status_code == (201 if name in ("admin", "almacen") else 403)
    assert balance(system, inventory)["quantity"] == ("99" if name in ("admin", "almacen") else "100")


def test_no_session_and_disabled_account_rejected(system, inventory):
    for path in ["/inventory/balances", "/inventory/movements"]:
        assert system.client.get(path).status_code == 401
    assert system.client.post("/inventory/movements", json=body(inventory[1]),
        headers={"Idempotency-Key": str(uuid4())}).status_code == 401
    warehouse = system.headers("almacen")
    assert system.client.patch(f'/users/{system.users["almacen"]}', headers=inventory[0],
        json={"is_active": False, "reason": "Baja temporal"}).status_code == 200
    assert post(system, inventory, headers=warehouse).status_code == 401
    assert balance(system, inventory)["quantity"] == "0"


@pytest.mark.parametrize("changes", [
    {"quantity": "0"}, {"quantity": "-1"}, {"quantity": "1.5"}, {"quantity": "1.0001"},
    {"quantity": "NaN"}, {"quantity": "Infinity"}, {"quantity": True}, {"quantity": 1.2},
    {"quantity": "1000000000000"}, {"quantity": "1e2"}, {"quantity": "1.0000"},
    {"unit": "kg"}, {"unit": "caja"}, {"kind": "ajuste"}, {"kind": "devolucion"},
    {"reference": "   "}, {"reason": "  "}, {"actor_id": str(uuid4())},
    {"balance_after": "500"}, {"occurred_at": "2025-01-01T00:00:00Z"},
])
def test_invalid_movement_rejected_without_change(system, inventory, changes):
    response = post(system, inventory, **changes)
    assert response.status_code == 422, response.text
    assert balance(system, inventory)["quantity"] == "0"
    assert balance(system, inventory)["version"] == 0
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0


@pytest.mark.parametrize("unit", ["kg", "m"])
def test_decimal_quantities_are_exact_and_never_rounded(system, inventory, unit):
    headers = inventory[0]
    response = system.client.post("/materials", headers=headers,
        json={"sku": "DECIMAL", "name": "Material decimal", "unit": unit})
    material_id = response.json()["id"]
    decimal_inventory = (headers, material_id)
    for quantity in ["0.1", "0.2"]:
        assert post(system, decimal_inventory, quantity=quantity, unit=unit).status_code == 201
    assert Decimal(balance(system, decimal_inventory)["quantity"]) == Decimal("0.3")
    assert post(system, decimal_inventory, kind="salida", quantity="0.001", unit=unit).status_code == 201
    assert Decimal(balance(system, decimal_inventory)["quantity"]) == Decimal("0.299")
    assert post(system, decimal_inventory, quantity="0.0001", unit=unit).status_code == 422
    assert Decimal(balance(system, decimal_inventory)["quantity"]) == Decimal("0.299")


def test_idempotent_retry_returns_original_and_audits_replay(system, inventory):
    key = uuid4()
    first = post(system, inventory, key=key)
    assert first.status_code == 201
    # El saldo cambió después; la respuesta del reintento sigue siendo la original.
    assert post(system, inventory, kind="salida", quantity="10").status_code == 201
    replay = post(system, inventory, key=key)
    assert replay.status_code == 200 and replay.headers["Idempotency-Replayed"] == "true"
    assert replay.json() == first.json()
    assert balance(system, inventory)["quantity"] == "90"
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 2
        event = db.scalars(select(AuditEvent).where(AuditEvent.operation == "inventory.movement.replayed")).one()
        assert event.entity_id == UUID(first.json()["id"])
        assert event.correlation_id == replay.headers["X-Request-ID"]
        assert event.after["idempotency_key"] == str(key)


def test_key_cannot_be_reused_with_changed_data_or_actor(system, inventory):
    key = uuid4()
    assert post(system, inventory, key=key).status_code == 201
    assert post(system, inventory, key=key, quantity="99").status_code == 409
    assert post(system, inventory, key=key, reason="Otro motivo").status_code == 409
    assert post(system, inventory, key=key, headers=system.headers("almacen")).status_code == 409
    assert balance(system, inventory)["quantity"] == "100"


def test_missing_invalid_key_and_unknown_material(system, inventory):
    assert system.client.post("/inventory/movements", headers=inventory[0],
                              json=body(inventory[1])).status_code == 422
    assert post(system, inventory, key="not-a-uuid").status_code == 422
    assert post(system, inventory, material_id=str(uuid4())).status_code == 404
    assert balance(system, inventory)["version"] == 0


def test_inactive_material_preserves_history_blocks_new_but_allows_retry(system, inventory):
    key = uuid4()
    initial = post(system, inventory, key=key)
    assert initial.status_code == 201
    assert system.client.patch(f"/materials/{inventory[1]}", headers=inventory[0],
        json={"is_active": False, "reason": "Material fuera de uso"}).status_code == 200
    assert post(system, inventory).status_code == 409
    assert post(system, inventory, kind="salida", quantity="1").status_code == 409
    assert post(system, inventory, key=key).json() == initial.json()
    assert balance(system, inventory)["quantity"] == "100"
    assert balance(system, inventory)["is_active"] is False
    assert system.client.get("/inventory/balances?is_active=true", headers=inventory[0]).json() == []


def test_movements_and_audit_rollback_together_and_key_can_retry(system, inventory, monkeypatch):
    import app.inventory.service as service
    original_audit = service.audit
    key = uuid4()

    def fail(*args, **kwargs):
        raise SQLAlchemyError("Simulated failure after database stock update")

    monkeypatch.setattr(service, "audit", fail)
    assert post(system, inventory, key=key).status_code == 503
    assert balance(system, inventory)["quantity"] == "0"
    assert balance(system, inventory)["version"] == 0
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0
    monkeypatch.setattr(service, "audit", original_audit)
    assert post(system, inventory, key=key).status_code == 201
    assert balance(system, inventory)["version"] == 1


def test_concurrent_outflows_cannot_overdraw(system, inventory):
    assert post(system, inventory).status_code == 201
    barrier = Barrier(2)
    headers = [system.headers("almacen"), inventory[0]]

    def withdraw(pair):
        quantity, actor_headers = pair
        barrier.wait(timeout=5)
        return post(system, inventory, headers=actor_headers, kind="salida", quantity=quantity).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(withdraw, zip(["70", "50"], headers)))
    assert sorted(codes) == [201, 409]
    assert balance(system, inventory)["quantity"] in ("30", "50")
    assert balance(system, inventory)["version"] == 2
    with Session(system.engine) as db:
        movements = db.scalars(select(StockMovement).order_by(StockMovement.stock_version)).all()
        assert len(movements) == 2 and movements[1].balance_before == movements[0].balance_after


@pytest.mark.parametrize("same_payload", [True, False])
def test_concurrent_same_key_applies_once(system, inventory, same_payload):
    barrier, key = Barrier(2), uuid4()

    def submit(quantity):
        barrier.wait(timeout=5)
        return post(system, inventory, key=key, quantity=quantity).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(submit, ["100", "100" if same_payload else "200"]))
    assert sorted(codes) == ([200, 201] if same_payload else [201, 409])
    assert balance(system, inventory)["version"] == 1
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 1


def test_queries_filters_pagination_and_no_mutation_routes(system, inventory):
    first = post(system, inventory)
    second = post(system, inventory, kind="salida", quantity="1")
    assert first.status_code == second.status_code == 201
    headers = inventory[0]
    rows = system.client.get("/inventory/movements?limit=1&offset=1", headers=headers).json()
    assert rows[0]["id"] == first.json()["id"]
    rows = system.client.get(f"/inventory/movements?material_id={inventory[1]}&kind=salida", headers=headers).json()
    assert len(rows) == 1 and rows[0]["id"] == second.json()["id"]
    for route in ("balances", "movements"):
        assert system.client.get(f"/inventory/{route}/{uuid4()}", headers=headers).status_code == 404
        assert system.client.get(f"/inventory/{route}?limit=101", headers=headers).status_code == 422
        assert system.client.get(f"/inventory/{route}?offset=-1", headers=headers).status_code == 422
    path = f'/inventory/movements/{first.json()["id"]}'
    assert system.client.delete(path, headers=headers).status_code == 405
    assert system.client.patch(path, headers=headers, json={"quantity": "200"}).status_code == 405


def sql_movement(connection, system, material_id, **changes):
    values = {"id": uuid4(), "material_id": UUID(material_id), "kind": "entrada", "quantity": Decimal("1"),
              "unit": "pza", "reference": "SQL-TEST", "reason": "Prueba de integridad",
              "actor_id": system.users["admin"], "idempotency_key": uuid4(), **changes}
    connection.execute(text("""INSERT INTO stock_movements
        (id, material_id, kind, quantity, unit, reference, reason, actor_id, idempotency_key)
        VALUES (:id, :material_id, :kind, :quantity, :unit, :reference, :reason, :actor_id, :idempotency_key)"""), values)


@pytest.mark.parametrize("changes", [
    {"quantity": Decimal("-1")}, {"quantity": Decimal("0")}, {"quantity": Decimal("0.5")},
    {"quantity": Decimal("0.0001"), "unit": "kg"}, {"quantity": Decimal("1.0000"), "unit": "kg"},
    {"quantity": Decimal("NaN")},
    {"quantity": Decimal("Infinity")}, {"quantity": Decimal("1000000000000")},
    {"unit": "kg"}, {"kind": "salida", "quantity": Decimal("101")}, {"kind": "ajuste"},
])
def test_postgres_rejects_invalid_movements_without_api(system, inventory, changes):
    assert post(system, inventory).status_code == 201
    # Un material decimal permite comprobar escala independientemente de unidad.
    target = inventory[1]
    if changes.get("unit") == "kg" and "quantity" in changes:
        target = system.client.post("/materials", headers=inventory[0],
            json={"sku": "KILOS", "name": "Material en kg", "unit": "kg"}).json()["id"]
    with system.engine.connect() as connection:
        with pytest.raises(IntegrityError):
            sql_movement(connection, system, target, **changes)
        connection.rollback()
    assert balance(system, inventory)["quantity"] == "100"
    assert balance(system, inventory)["version"] == 1


@pytest.mark.parametrize("command", [
    "UPDATE stock_movements SET quantity = 2", "DELETE FROM stock_movements", "TRUNCATE stock_movements CASCADE",
    "UPDATE stock_balances SET quantity = -1", "UPDATE stock_balances SET quantity = 200",
    "DELETE FROM stock_balances", "TRUNCATE stock_balances",
    "UPDATE materials SET unit = 'kg'",
])
def test_postgres_protects_ledger_and_balance(system, inventory, command):
    assert post(system, inventory).status_code == 201
    with system.engine.connect() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(text(command))
        connection.rollback()
    assert balance(system, inventory)["quantity"] == "100"
    assert balance(system, inventory)["version"] == 1


def test_postgres_rejects_actor_inactive_material_and_duplicate_key(system, inventory):
    key = uuid4()
    assert post(system, inventory, key=key).status_code == 201
    for changes in [{"actor_id": system.users["compras"]}, {"idempotency_key": key}]:
        with system.engine.connect() as connection:
            with pytest.raises(IntegrityError):
                sql_movement(connection, system, inventory[1], **changes)
            connection.rollback()
    assert system.client.patch(f"/materials/{inventory[1]}", headers=inventory[0],
        json={"is_active": False, "reason": "Prueba de inactivo"}).status_code == 200
    with system.engine.connect() as connection:
        with pytest.raises(IntegrityError):
            sql_movement(connection, system, inventory[1])
        connection.rollback()
    assert balance(system, inventory)["quantity"] == "100"


def test_database_concurrency_also_protects_stock(system, inventory):
    assert post(system, inventory).status_code == 201
    barrier = Barrier(2)

    def withdraw(quantity):
        with system.engine.begin() as connection:
            barrier.wait(timeout=5)
            try:
                sql_movement(connection, system, inventory[1], kind="salida", quantity=Decimal(quantity))
                return "accepted"
            except IntegrityError:
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(withdraw, ["70", "50"])) == ["accepted", "rejected"]
    assert balance(system, inventory)["quantity"] in ("30", "50")
    assert balance(system, inventory)["version"] == 2


def test_stock_version_detects_intermediate_changes(system, inventory):
    assert post(system, inventory).status_code == 201
    original = balance(system, inventory)
    assert post(system, inventory, kind="salida", quantity="5").status_code == 201
    assert post(system, inventory, quantity="5").status_code == 201
    final = balance(system, inventory)
    assert final["quantity"] == original["quantity"]
    assert final["version"] == original["version"] + 2


def test_capacity_overflow_has_no_effect(system, inventory):
    assert post(system, inventory, quantity="999999999999").status_code == 201
    assert post(system, inventory, quantity="1").status_code == 409
    assert balance(system, inventory)["quantity"] == "999999999999"


def test_migration_initializes_existing_materials_without_fabricating_movements(temporary_engine):
    migrate(temporary_engine, "0003_materials")
    material_id = uuid4()
    with temporary_engine.begin() as connection:
        connection.execute(text("INSERT INTO materials (id, sku, name, unit) VALUES (:id, 'EXISTENTE', 'Material previo', 'pza')"), {"id": material_id})
    migrate(temporary_engine)
    with Session(temporary_engine) as db:
        assert db.get(Material, material_id).sku == "EXISTENTE"
        assert db.get(StockBalance, material_id).quantity == 0
        assert db.get(StockBalance, material_id).version == 0
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0
    migrate(temporary_engine, "0003_materials", downgrade=True)
    with Session(temporary_engine) as db:
        assert db.get(Material, material_id).sku == "EXISTENTE"
    migrate(temporary_engine)
