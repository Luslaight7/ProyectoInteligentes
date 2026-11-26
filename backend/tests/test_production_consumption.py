"""Salidas vinculadas, auditadas y descontadas en una sola transacción."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from test_production_bom import create_bom, create_material
from test_production_plans import create_plan, keyed, recipe, transition


def movement_data(material, quantity):
    return {"material_id": material["id"], "quantity": quantity, "unit": material["unit"],
            "reference": "FABRICACION-01", "reason": "Entrega de material para el plan"}


def ordinary(system, material, quantity, kind="entrada", headers=None):
    return system.client.post("/inventory/movements", headers=headers or keyed(system.headers()),
                              json={**movement_data(material, quantity), "kind": kind})


def consume(system, plan, material, quantity, headers):
    return system.client.post(f"/production-plans/{plan['id']}/consumptions", headers=headers,
                              json=movement_data(material, quantity))


def requirements(system, plan, headers):
    response = system.client.get(f"/production-plans/{plan['id']}", headers=headers)
    assert response.status_code == 200, response.text
    return {line["material_id"]: line for line in response.json()["requirements"]}


def test_planned_and_started_consumptions_and_excess(system, recipe):
    product, material, _ = recipe
    plan = create_plan(system, product)
    assert ordinary(system, material, "300").status_code == 201
    warehouse = system.headers("almacen")
    first_key = keyed(warehouse)
    first = consume(system, plan, material, "50", first_key)
    assert first.status_code == 201, first.text
    assert first.json()["production_plan_id"] == plan["id"]
    assert Decimal(first.json()["balance_after"]) == 250
    line = requirements(system, plan, warehouse)[material["id"]]
    assert Decimal(line["consumed_quantity"]) == 50 and Decimal(line["pending_quantity"]) == 150
    assert ordinary(system, material, "1", "salida").status_code == 201
    assert transition(system, plan, "start", keyed(system.headers("produccion"))).status_code == 200
    second = consume(system, plan, material, "155", keyed(warehouse))
    assert second.status_code == 201, second.text
    assert Decimal(second.json()["balance_after"]) == 94
    line = requirements(system, plan, warehouse)[material["id"]]
    assert Decimal(line["consumed_quantity"]) == 205
    assert Decimal(line["pending_quantity"]) == 0 and Decimal(line["excess_quantity"]) == 5
    assert consume(system, plan, material, "95", keyed(warehouse)).status_code == 409
    assert transition(system, plan, "complete", keyed(system.headers())).status_code == 200
    assert consume(system, plan, material, "1", keyed(warehouse)).status_code == 409
    retry = consume(system, plan, material, "50", first_key)
    assert retry.status_code == 200 and retry.json() == first.json()
    assert retry.headers["Idempotency-Replayed"] == "true"
    other_plan = create_plan(system, product)
    assert consume(system, other_plan, material, "50", first_key).status_code == 409
    assert ordinary(system, material, "50", "salida", first_key).status_code == 409
    history = system.client.get("/inventory/movements", headers=warehouse,
                                params={"production_plan_id": plan["id"]}).json()
    assert {row["id"] for row in history} == {first.json()["id"], second.json()["id"]}


def test_cancel_and_replace_bom_preserves_delivered_material(system, recipe):
    product, material, _ = recipe
    plan = create_plan(system, product)
    admin = system.headers()
    assert ordinary(system, material, "100").status_code == 201
    assert consume(system, plan, material, "10", keyed(admin)).status_code == 201
    other = create_material(system, sku="OTRA-SOLERA")
    bom = create_bom(system, product["id"], other).json()
    changed = system.client.patch(f"/production-plans/{plan['id']}", headers=keyed(admin),
        json={"bom_version_id": bom["id"], "reason": "Adoptar otra BOM"})
    assert changed.status_code == 200
    retained = requirements(system, plan, admin)[material["id"]]
    assert Decimal(retained["excess_quantity"]) == 10
    assert Decimal(retained["pending_quantity"]) == 0
    assert consume(system, plan, material, "1", keyed(admin)).status_code == 409
    assert transition(system, plan, "cancel", keyed(admin)).status_code == 200
    assert consume(system, plan, other, "1", keyed(admin)).status_code == 409
    balance = system.client.get(f"/inventory/balances/{material['id']}", headers=admin).json()
    assert Decimal(balance["quantity"]) == 90


def test_production_and_purchasing_cannot_record_physical_consumption(system, recipe):
    product, material, _ = recipe
    plan = create_plan(system, product)
    for role in ["produccion", "compras"]:
        assert consume(system, plan, material, "1", keyed(system.headers(role))).status_code == 403


@pytest.mark.parametrize("kind,use_other_material", [("entrada", False), ("salida", True)])
def test_database_rejects_invalid_link(system, recipe, kind, use_other_material):
    product, material, _ = recipe
    plan = create_plan(system, product)
    if use_other_material:
        material = create_material(system, sku="SIN-BOM")
    assert ordinary(system, material, "100").status_code == 201
    with pytest.raises(IntegrityError), system.engine.begin() as connection:
        connection.execute(text("""
            INSERT INTO stock_movements
              (id, material_id, kind, quantity, unit, reference, reason, actor_id, idempotency_key, production_plan_id)
            VALUES (:id, :material, :kind, 1, :unit, 'TEST', 'Prueba de validación', :actor, :key, :plan)
        """), {"id": uuid4(), "material": UUID(material["id"]), "kind": kind, "unit": material["unit"],
                "actor": system.users["almacen"], "key": uuid4(), "plan": UUID(plan["id"])})


def test_concurrent_linked_consumptions_preserve_balance(system, recipe):
    product, material, _ = recipe
    plan = create_plan(system, product)
    assert ordinary(system, material, "70").status_code == 201
    warehouse = system.headers("almacen")
    barrier = Barrier(2)

    def submit(_):
        barrier.wait(timeout=5)
        return consume(system, plan, material, "50", keyed(warehouse)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [201, 409]
    line = requirements(system, plan, warehouse)[material["id"]]
    assert Decimal(line["consumed_quantity"]) == 50 and Decimal(line["pending_quantity"]) == 150
