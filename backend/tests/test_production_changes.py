"""Autorizaciones de producción con datos y transacciones reales."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory.models import StockMovement
from app.models import AuditEvent
from test_production_bom import create_bom, create_material
from test_production_consumption import consume, ordinary, requirements
from test_production_plans import create_plan, keyed, recipe, transition


def path(plan):
    return f"/production-plans/{plan['id']}/change-requests"


def request(system, plan, headers, **changes):
    data = {"action": "modify", "changes": {"quantity": 130}, "reason": "Alcance de fabricación ajustado"}
    return system.client.post(path(plan), headers=headers, json=data | changes)


def review(system, plan, row, headers, decision="approve"):
    return system.client.post(f"{path(plan)}/{row['id']}/{decision}", headers=headers,
                              json={"reason": "Revisión independiente de producción"})


def start(system, product):
    plan = create_plan(system, product)
    assert transition(system, plan, "start", keyed(system.headers("produccion"))).status_code == 200
    return plan


def test_approve_recalculates_pending_from_actual_consumption(system, recipe):
    product, material, _ = recipe
    plan = start(system, product)
    admin = system.headers()
    pro = system.headers("produccion")
    assert ordinary(system, material, "100").status_code == 201
    warehouse = system.headers("almacen")
    assert consume(system, plan, material, "50", keyed(warehouse)).status_code == 201
    creation_key = keyed(pro)
    result = request(system, plan, creation_key)
    assert result.status_code == 201, result.text
    row = result.json()
    assert row["status"] == "Pendiente"
    assert request(system, plan, creation_key).json() == row
    assert Decimal(requirements(system, plan, pro)[material["id"]]["pending_quantity"]) == 150
    assert review(system, plan, row, keyed(pro)).status_code == 403
    # Una entrega válida posterior a la solicitud se incorpora al pendiente al aprobar.
    assert consume(system, plan, material, "10", keyed(warehouse)).status_code == 201
    decision_key = keyed(admin)
    approved = review(system, plan, row, decision_key)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "Aprobada"
    assert review(system, plan, row, decision_key).json() == approved.json()
    assert review(system, plan, row, keyed(admin)).status_code == 409
    line = requirements(system, plan, pro)[material["id"]]
    assert Decimal(line["required_quantity"]) == 260
    assert Decimal(line["pending_quantity"]) == 200 and Decimal(line["consumed_quantity"]) == 60
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(StockMovement)) == 3
        event = db.scalars(select(AuditEvent).where(AuditEvent.operation == "production_plans.change.apply")).one()
        assert event.before["quantity"] == 100 and event.after["quantity"] == 130


def test_same_admin_cannot_review_own_request_and_rejection_is_final(system, recipe):
    product, _, _ = recipe
    plan = start(system, product)
    admin = system.headers()
    response = system.client.post("/users", headers=admin,
        json={"username": "admin_revision", "password": system.password, "role": "ADM"})
    assert response.status_code == 201, response.text
    reviewer = system.headers("admin_revision")
    row = request(system, plan, keyed(admin)).json()
    assert review(system, plan, row, keyed(admin)).status_code == 403
    assert review(system, plan, row, keyed(admin), "reject").status_code == 403
    assert review(system, plan, row, keyed(reviewer), "reject").json()["status"] == "Rechazada"
    assert review(system, plan, row, keyed(reviewer)).status_code == 409
    assert system.client.get(f"/production-plans/{plan['id']}", headers=admin).json()["quantity"] == 100


def test_cancel_after_consumption_does_not_restock(system, recipe):
    product, material, _ = recipe
    plan = start(system, product)
    admin, pro = system.headers(), system.headers("produccion")
    assert ordinary(system, material, "100").status_code == 201
    assert consume(system, plan, material, "50", keyed(admin)).status_code == 201
    row = request(system, plan, keyed(pro), action="cancel", changes=None).json()
    assert review(system, plan, row, keyed(admin)).json()["status"] == "Aprobada"
    result = system.client.get(f"/production-plans/{plan['id']}", headers=admin).json()
    assert result["status"] == "Cancelado"
    assert Decimal(result["requirements"][0]["consumed_quantity"]) == 50
    assert Decimal(system.client.get(f"/inventory/balances/{material['id']}", headers=admin).json()["quantity"]) == 50


def test_concurrent_competing_reviews_audit_conflict_and_preserve_pending(system, recipe):
    product, _, _ = recipe
    plan = start(system, product)
    admin, pro = system.headers(), system.headers("produccion")
    rows = [request(system, plan, keyed(pro), changes={"quantity": quantity}).json() for quantity in (120, 130)]
    barrier = Barrier(2)

    def submit(row):
        barrier.wait(timeout=5)
        return review(system, plan, row, keyed(admin)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, rows)) == [200, 409]
    responses = system.client.get(path(plan), headers=admin).json()
    assert sorted(row["status"] for row in responses) == ["Aprobada", "Pendiente"]
    with Session(system.engine) as db:
        conflict = db.scalars(select(AuditEvent).where(AuditEvent.operation == "production_plans.change.conflict")).one()
        assert conflict.after["status"] == "Pendiente"


def test_bom_change_preserves_old_material_consumption(system, recipe):
    product, material, _ = recipe
    admin, pro = system.headers(), system.headers("produccion")
    plan = start(system, product)
    assert ordinary(system, material, "100").status_code == 201
    assert consume(system, plan, material, "50", keyed(admin)).status_code == 201
    other = create_material(system, sku="SOLERA-NUEVA")
    bom = create_bom(system, product["id"], other).json()
    row = request(system, plan, keyed(pro), changes={
        "quantity": 10, "bom_version_id": bom["id"], "planned_on": "2026-12-01"}).json()
    assert review(system, plan, row, keyed(admin)).status_code == 200
    lines = requirements(system, plan, pro)
    assert Decimal(lines[material["id"]]["excess_quantity"]) == 50
    assert Decimal(lines[material["id"]]["pending_quantity"]) == 0
    assert Decimal(lines[other["id"]]["pending_quantity"]) == 20
    assert system.client.get(f"/production-plans/{plan['id']}", headers=admin).json()["planned_on"] == "2026-12-01"


def test_rejects_invalid_states_and_payloads(system, recipe):
    product, _, _ = recipe
    plan = create_plan(system, product)
    pro = system.headers("produccion")
    assert request(system, plan, keyed(pro)).status_code == 409
    assert transition(system, plan, "start", keyed(pro)).status_code == 200
    assert request(system, plan, keyed(system.headers("compras"))).status_code == 403
    assert request(system, plan, keyed(pro), changes={"quantity": 100}).status_code == 422
    assert request(system, plan, keyed(pro), action="cancel").status_code == 422
    row = request(system, plan, keyed(pro)).json()
    assert transition(system, plan, "complete", keyed(pro)).status_code == 200
    assert review(system, plan, row, keyed(system.headers())).status_code == 409
    assert system.client.get(f"{path(plan)}/{row['id']}", headers=pro).json()["status"] == "Pendiente"
