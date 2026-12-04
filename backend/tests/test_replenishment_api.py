"""Configuración auditada y lectura del corte con PostgreSQL real."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent
from test_production_bom import create_bom, create_material, create_product
from test_production_plans import activate, keyed
from test_purchasing import call


def test_material_settings_require_admin_and_change_only_selected_material(system):
    first = create_material(system, sku="TORNILLO-M6", unit="pza")
    other = create_material(system, sku="OTRO-MAT", unit="kg")
    path = f"/replenishment/materials/{first['id']}/settings"
    headers = system.headers()
    initial = system.client.get(path, headers=headers)
    assert initial.status_code == 200, initial.text
    assert initial.json()["coverage_days"] is None
    assert initial.json()["effective_z"] == "1.28"
    body = {"coverage_days": 7, "manual_lead_days": 3, "minimum_stock": "20",
            "reason": "Parámetros de práctica para tornillos"}
    assert system.client.patch(path, json=body).status_code == 401
    for role in ("produccion", "almacen", "compras"):
        assert system.client.patch(path, headers=system.headers(role), json=body).status_code == 403
    updated = system.client.patch(path, headers=headers, json=body)
    assert updated.status_code == 200, updated.text
    assert updated.json()["coverage_days"] == 7 and updated.json()["minimum_stock"] == "20"
    assert system.client.patch(path, headers=headers, json=body).status_code == 200
    assert system.client.get(f"/replenishment/materials/{other['id']}/settings", headers=headers).json()["coverage_days"] is None
    assert system.client.patch(path, headers=headers, json={
        "minimum_stock": "0.5", "reason": "Valor fraccionario"}).status_code == 422
    assert system.client.patch(path, headers=headers, json={
        "coverage_days": True, "reason": "Valor inválido"}).status_code == 422
    assert system.client.patch(path, headers=headers, json={
        "reason": "Falta parámetro"}).status_code == 422
    cleared = system.client.patch(path, headers=headers, json={"minimum_stock": None, "reason": "Retirar mínimo"})
    assert cleared.status_code == 200 and cleared.json()["minimum_stock"] is None
    assert cleared.json()["manual_lead_days"] == 3
    with Session(system.engine) as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == UUID(first["id"]),
            AuditEvent.operation == "replenishment.settings.updated").order_by(AuditEvent.occurred_at)).all()
        assert len(events) == 2
        assert events[0].before["coverage_days"] is None and events[0].after["coverage_days"] == 7
        assert events[1].before["minimum_stock"] == "20" and events[1].after["minimum_stock"] is None


def test_projection_reads_plan_consumption_and_pending_balance_without_duplication(system):
    admin, buyer, warehouse = system.headers(), system.headers("compras"), system.headers("almacen")
    material = create_material(system, unit="pza")
    material_id = material["id"]
    projection_path = f"/replenishment/projections/{material_id}"
    first = system.client.get(projection_path, params={"horizon": 1}, headers=admin)
    assert first.status_code == 200, first.text
    today = date.fromisoformat(first.json()["local_day"])
    tomorrow = today + timedelta(days=1)

    product = create_product(system)
    bom = create_bom(system, product["id"], material).json()
    activate(system, product, bom)
    plan = system.client.post("/production-plans", headers=keyed(admin), json={
        "product_id": product["id"], "quantity": 100, "planned_on": tomorrow.isoformat(),
        "reason": "Plan confirmado para la proyección"})
    assert plan.status_code == 201, plan.text
    old = system.client.post("/production-plans", headers=keyed(admin), json={
        "product_id": product["id"], "quantity": 4, "planned_on": (today - timedelta(days=1)).isoformat(),
        "reason": "Plan vencido para la prueba"})
    assert old.status_code == 201, old.text
    supplier = call(system, "/suppliers", {"code": "SIM-AB", "name": "Proveedor de prueba"}, headers=buyer)
    assert supplier.status_code == 201, supplier.text
    order = call(system, "/purchase-orders", {
        "supplier_id": supplier.json()["id"], "external_reference": "OC-SNAPSHOT",
        "ordered_on": today.isoformat(), "reason": "Compra registrada externamente",
        "lines": [{"material_id": material_id, "unit": "pza", "ordered_quantity": "100",
                   "expected_on": tomorrow.isoformat()}],
    }, headers=buyer)
    assert order.status_code == 201, order.text
    purchase = order.json()
    path = f"/purchase-orders/{purchase['id']}"
    assert call(system, path + "/activate", {"reason": "Confirmar pedido externo"}, headers=buyer).status_code == 200
    received = call(system, path + "/receipts", {
        "line_id": purchase["lines"][0]["id"], "quantity": "40", "unit": "pza",
        "reference": "ENTRADA-SNAPSHOT", "reason": "Recepción física parcial",
    }, headers=warehouse)
    assert received.status_code == 201, received.text
    consumed = system.client.post(f"/production-plans/{plan.json()['id']}/consumptions", headers=keyed(warehouse),
        json={"material_id": material_id, "quantity": "6", "unit": "pza",
              "reference": "FAB-SNAPSHOT", "reason": "Salida del plan"})
    assert consumed.status_code == 201, consumed.text

    result = system.client.get(projection_path, params={"horizon": 2}, headers=buyer)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["overdue_plan_ids"] == [old.json()["id"]]
    d1, d2 = body["projection"]["days"]
    assert Decimal(d1["opening"]) == 34
    assert Decimal(d2["known_demand"]) == 194
    assert Decimal(d2["shortage"]) == 160
    assert Decimal(d2["expected_receipts"][0]["quantity"]) == 60
    assert Decimal(d2["closing"]) == 60
    assert d2["complete"] is False
    demand = system.client.get("/replenishment/demand", params={"horizon": 2}, headers=buyer)
    assert demand.status_code == 200, demand.text
    assert demand.json()["days"][1]["products"][0]["additional_status"] == "unknown_forecast"
    recommendations = system.client.get("/replenishment/recommendations", headers=buyer,
                                        params={"material_id": material_id, "horizon": 2})
    assert recommendations.status_code == 200, recommendations.text
    item, = recommendations.json()["recommendations"]
    assert item["critical_risk"] is True and item["quantity"] is None
    assert "coverage_not_configured" in item["warnings"]
    assert system.client.get(f"/replenishment/projections/{uuid4()}", headers=buyer).status_code == 404
