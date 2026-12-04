"""Planes reales en PostgreSQL, independientes de las salidas físicas."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.inventory.models import StockMovement
from app.models import AuditEvent
from app.production.models import ProductionPlan
from test_production_bom import create_bom, create_material, create_product


def activate(system, product, bom):
    response = system.client.post(
        f"/products/{product['id']}/bom-versions/{bom['id']}/activate",
        headers=system.headers(), json={"reason": "Activar receta de prueba"})
    assert response.status_code == 200, response.text


@pytest.fixture
def recipe(system):
    product, material = create_product(system), create_material(system)
    bom = create_bom(system, product["id"], material, quantity="2").json()
    activate(system, product, bom)
    return product, material, bom


def keyed(headers, key=None):
    return {**headers, "Idempotency-Key": str(key or uuid4())}


def plan_data(product, **changes):
    return {"product_id": product["id"], "quantity": 100, "planned_on": "2026-11-28",
            "reason": "Plan de prueba para sábado", **changes}


def create_plan(system, product, headers=None):
    response = system.client.post("/production-plans", headers=keyed(headers or system.headers("produccion")),
                                  json=plan_data(product))
    assert response.status_code == 201, response.text
    return response.json()


def transition(system, plan, action, headers):
    return system.client.post(f"/production-plans/{plan['id']}/transitions/{action}",
                              headers=headers, json={"reason": "Transición de prueba"})


def test_plan_keeps_pinned_bom_when_another_is_activated(system, recipe):
    product, material, bom = recipe
    owner = system.headers("produccion")
    plan = create_plan(system, product, owner)
    assert plan["planned_on"] == "2026-11-28"
    assert plan["bom_version_id"] == bom["id"]
    assert plan["status"] == "Planificado"
    assert plan["requirements"] == [{"material_id": material["id"], "unit": "kg",
        "quantity_per_product": "2", "required_quantity": "200", "consumed_quantity": "0",
        "pending_quantity": "200", "excess_quantity": "0"}]
    assert transition(system, plan, "start", keyed(owner)).json()["status"] == "En proceso"
    v2 = create_bom(system, product["id"], material, quantity="2.500").json()
    activate(system, product, v2)
    path = f"/production-plans/{plan['id']}"
    for role in ["admin", "compras", "almacen", "produccion"]:
        body = system.client.get(path, headers=system.headers(role)).json()
        assert body["bom_version_number"] == 1
        assert body["requirements"] == plan["requirements"]
    assert create_plan(system, product)["bom_version_number"] == 2
    assert system.client.patch(path, headers=keyed(owner),
        json={"quantity": 120, "reason": "Editar un plan iniciado"}).status_code == 409
    assert transition(system, plan, "cancel", keyed(owner)).status_code == 409
    assert transition(system, plan, "complete", keyed(owner)).json()["status"] == "Completado"
    assert system.client.patch(path, headers=keyed(owner),
        json={"quantity": 120, "reason": "Editar un plan completado"}).status_code == 409
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 0


def test_planned_bom_adoption_is_explicit_and_audited(system, recipe):
    product, material, bom = recipe
    plan = create_plan(system, product)
    v2 = create_bom(system, product["id"], material, quantity="2.125").json()
    activate(system, product, v2)
    path = f"/production-plans/{plan['id']}"
    admin = system.headers()
    assert system.client.get(path, headers=admin).json()["bom_version_id"] == bom["id"]
    result = system.client.patch(path, headers=keyed(admin), json={
        "bom_version_id": v2["id"], "quantity": 3, "reason": "Adoptar receta v2"})
    assert result.status_code == 200, result.text
    assert result.json()["bom_version_id"] == v2["id"]
    assert Decimal(result.json()["requirements"][0]["required_quantity"]) == Decimal("6.375")
    with Session(system.engine) as db:
        event = db.scalars(select(AuditEvent).where(AuditEvent.operation == "production_plans.update")).one()
        assert event.before["bom_version_id"] == bom["id"]
        assert event.after["bom_version_id"] == v2["id"]
        assert event.reason == "Adoptar receta v2"


@pytest.mark.parametrize("role", ["compras", "almacen"])
def test_other_roles_cannot_mutate_plans(system, recipe, role):
    product, _, _ = recipe
    plan = create_plan(system, product)
    headers = system.headers(role)
    assert system.client.post("/production-plans", headers=keyed(headers),
                              json=plan_data(product)).status_code == 403
    assert system.client.patch(f"/production-plans/{plan['id']}", headers=keyed(headers),
                              json={"quantity": 101, "reason": "Cambio denegado"}).status_code == 403
    for action in ["start", "complete", "cancel"]:
        assert transition(system, plan, action, keyed(headers)).status_code == 403
    assert system.client.get("/production-plans").status_code == 401


def test_idempotency_and_cancel_planned(system, recipe):
    product, _, _ = recipe
    headers = keyed(system.headers())
    data = plan_data(product)
    first = system.client.post("/production-plans", headers=headers, json=data)
    second = system.client.post("/production-plans", headers=headers, json=data)
    assert first.status_code == 201 and second.status_code == 200
    assert second.headers["Idempotency-Replayed"] == "true"
    assert first.json() == second.json()
    assert system.client.post("/production-plans", headers=headers,
                              json={**data, "quantity": 101}).status_code == 409
    plan = first.json()
    assert transition(system, plan, "complete", keyed(system.headers())).status_code == 409
    headers = keyed(system.headers("produccion"))
    assert transition(system, plan, "cancel", headers).json()["status"] == "Cancelado"
    assert transition(system, plan, "cancel", headers).headers["Idempotency-Replayed"] == "true"
    assert transition(system, plan, "start", keyed(system.headers())).status_code == 409
    assert system.client.patch(f"/production-plans/{plan['id']}", headers=keyed(system.headers()),
                              json={"quantity": 101, "reason": "Plan cancelado"}).status_code == 409
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(ProductionPlan)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == "production_plans.cancel")) == 1


def test_wrong_bom_rejected_in_api_and_database(system, recipe):
    product, material, _ = recipe
    plan = create_plan(system, product)
    response = system.client.post("/products", headers=system.headers(),
                                  json={"sku": "OTRO", "name": "Otro tablero"})
    other = response.json()
    invalid_bom = create_bom(system, other["id"], material).json()
    path = f"/production-plans/{plan['id']}"
    assert system.client.patch(path, headers=keyed(system.headers()),
        json={"bom_version_id": invalid_bom["id"], "reason": "Producto distinto"}).status_code == 409
    with pytest.raises(IntegrityError), system.engine.begin() as connection:
        connection.execute(text("UPDATE production_plans SET bom_version_id=:bom WHERE id=:plan"),
                           {"bom": UUID(invalid_bom["id"]), "plan": UUID(plan["id"])})


def test_create_requires_active_product_with_bom_and_positive_whole_quantity(system, recipe):
    product, _, _ = recipe
    headers = system.headers()
    for quantity in [0, -1, 1.5, True]:
        assert system.client.post("/production-plans", headers=keyed(headers),
                                  json=plan_data(product, quantity=quantity)).status_code == 422
    other = system.client.post("/products", headers=headers, json={"sku": "SIN-BOM", "name": "Sin receta"}).json()
    assert system.client.post("/production-plans", headers=keyed(headers),
                              json=plan_data(other)).status_code == 409
    system.client.patch(f"/products/{product['id']}", headers=headers,
                        json={"is_active": False, "reason": "Producto retirado"})
    assert system.client.post("/production-plans", headers=keyed(headers),
                              json=plan_data(product)).status_code == 409


def test_concurrent_start_and_cancel_have_only_one_effect(system, recipe):
    product, _, _ = recipe
    plan = create_plan(system, product)
    barrier = Barrier(2)
    headers = {role: keyed(system.headers(role)) for role in ["admin", "produccion"]}

    def attempt(case):
        action, role = case
        barrier.wait(timeout=5)
        return transition(system, plan, action, headers[role]).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, [("start", "admin"), ("cancel", "produccion")])) == [200, 409]
