"""Seguimiento operativo y trazabilidad de compras manuales."""

from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.inventory.models import StockBalance
from test_production_bom import create_material
from test_purchasing import call
from test_replenishment_forecasts import input_for

BASE = "/replenishment/recommendation-cases"
REVISION = {"horizon": 4, "reason": "Revisar la necesidad de abastecimiento"}


def configured_material(system, *, simulation=False):
    material_id = create_material(system, unit="pza")["id"]
    admin = system.headers()
    response = system.client.get(f"/replenishment/projections/{material_id}", headers=admin, params={"horizon": 1})
    assert response.status_code == 200, response.text
    today = response.json()["local_day"]
    configured = system.client.patch(f"/replenishment/materials/{material_id}/settings", headers=admin, json={
        "coverage_days": 3, "manual_lead_days": 0, "reason": "Configurar cobertura de esta prueba"})
    assert configured.status_code == 200, configured.text
    classification = {} if simulation else {"source": "operational", "quality": "baseline", "method": "moving_average"}
    forecast = input_for(date.fromisoformat(today), material_id=material_id, quantities=["0", "100", "0", "0"],
                         **classification)
    posted = system.client.post("/replenishment/forecasts", headers=admin, json=forecast)
    assert posted.status_code == 201, posted.text
    return material_id, today, forecast["publication_id"]


def make_order(system, supplier_id, material_id, today, quantity):
    created = call(system, "/purchase-orders", {
        "external_reference": f"EXT-{quantity}", "supplier_id": supplier_id, "ordered_on": today,
        "lines": [{"material_id": material_id, "unit": "pza", "ordered_quantity": quantity, "expected_on": today}],
        "reason": "Registrar pedido externo de prueba"}, name="compras")
    assert created.status_code == 201, created.text
    order = created.json()
    return f"/purchase-orders/{order['id']}", order["lines"][0]["id"]


def test_purchases_cover_recommendation_without_adding_physical_stock(system):
    material_id, today, publication_id = configured_material(system)
    revision_path = f"{BASE}/materials/{material_id}/revisions"
    initial = call(system, revision_path, REVISION, name="compras")
    assert initial.status_code == 201, initial.text
    event = initial.json()
    assert event["result"]["forecast_publication_ids"] == [publication_id]
    assert Decimal(event["result"]["recommendation"]["quantity"]) == 100
    case_path = f"{BASE}/{event['case_id']}"
    reader = system.headers("produccion")

    def check(state, managed, received, remaining):
        response = system.client.get(case_path, headers=reader)
        assert response.status_code == 200, response.text
        case = response.json()
        assert case["state"] == state
        assert Decimal(case["managed_quantity"]) == managed
        assert Decimal(case["received_linked_quantity"]) == received
        assert Decimal(case["remaining_recommended"]) == remaining
        with Session(system.engine) as db:
            assert db.get(StockBalance, UUID(material_id)).quantity == received
        return case

    check("Pendiente", 0, 0, 100)
    created = call(system, "/suppliers", {"code": "PROV-EXT", "name": "Proveedor externo"}, name="compras")
    assert created.status_code == 201, created.text
    supplier_id = created.json()["id"]
    for quantity, managed, remaining, state in [
        ("40", 40, 60, "Gestionada parcialmente"), ("60", 100, 0, "Gestionada"),
    ]:
        order_path, line_id = make_order(system, supplier_id, material_id, today, quantity)
        data = {"line_id": line_id, "quantity": quantity, "reason": "Asociar el pedido confirmado"}
        assert call(system, case_path + "/links", data, name="compras").status_code == 409
        activated = call(system, order_path + "/activate", {"reason": "Confirmar pedido externo"}, name="compras")
        assert activated.status_code == 200, activated.text
        assert call(system, case_path + "/links", data, name="almacen").status_code == 403
        key = uuid4()
        linked = call(system, case_path + "/links", data, name="compras", key=key)
        assert linked.status_code == 201, linked.text
        repeated = call(system, case_path + "/links", data, name="compras", key=key)
        assert repeated.status_code == 200 and repeated.json() == linked.json()
        assert call(system, case_path + "/links", data, name="compras").status_code == 409
        check(state, managed, 0, remaining)
        if quantity == "40":
            first_order, first_line = order_path, line_id
            revised = call(system, revision_path, REVISION)
            assert revised.status_code == 201, revised.text
            assert revised.json()["case_id"] == event["case_id"]
            assert Decimal(revised.json()["result"]["recommendation"]["quantity"]) == 60

    received = call(system, first_order + "/receipts", {
        "line_id": first_line, "quantity": "10", "unit": "pza", "reference": "ENTREGA-EXT-01",
        "reason": "Confirmar recepción física"}, name="almacen")
    assert received.status_code == 201, received.text
    check("Gestionada", 100, 10, 0)
    cancelled = call(system, f"{order_path}/lines/{line_id}/cancellations",
                     {"quantity": "60", "reason": "Cancelar saldo externo"}, name="compras")
    assert cancelled.status_code == 200, cancelled.text
    case = check("Gestionada parcialmente", 40, 10, 60)
    assert len(case["links"]) == 2

    for action, state in [("postpone", "Pospuesta"), ("discard", "Descartada"), ("resume", "Gestionada parcialmente")]:
        result = call(system, case_path + "/status", {"action": action, "reason": "Registrar decisión de Compras"}, name="compras")
        assert result.status_code == 201, result.text
        check(state, 40, 10, 60)
    assert system.client.get(case_path).status_code == 401
    events = system.client.get(case_path + "/events", headers=reader).json()
    assert [item["action"] for item in events] == ["resume", "discard", "postpone", "link", "revision", "link", "revision"]
    assert events[-1] == event
    listed = system.client.get(BASE, headers=reader, params={"material_id": material_id})
    assert listed.json() == [event["case_id"]]


def test_simulated_need_cannot_start_operational_tracking(system):
    material_id, _, _ = configured_material(system, simulation=True)
    path = f"{BASE}/materials/{material_id}/revisions"
    assert call(system, path, REVISION, name="produccion").status_code == 403
    response = call(system, path, REVISION, name="compras")
    assert response.status_code == 409, response.text
    listed = system.client.get(BASE, headers=system.headers(), params={"material_id": material_id})
    assert listed.json() == []
