"""Recorrido reproducible del semáforo en un esquema temporal de PostgreSQL."""

from datetime import date, timedelta
from decimal import Decimal

from test_production_bom import create_material
from test_production_plans import keyed
from test_replenishment_forecasts import input_for


def test_demo_prioridades_de_compra(system):
    admin = system.headers()
    buyer = system.headers("compras")
    scenarios = (
        ("ALTA", 20, 10, "Alta", 0, 30, "calculable"),
        ("MEDIA", 60, 10, "Media", 4, 30, "calculable"),
        ("PREVENTIVA", 110, 10, "Preventiva", 9, 30, "calculable"),
        ("SIN-COMPRA", 400, 10, None, None, 0, "no_need"),
        ("SIN-DATOS", 400, None, None, None, 0, "partial"),
    )
    print("\nEscenario | Stock | Demanda/día | Prioridad | Fecha límite | Compra | Estado")
    for code, stock, demand, priority, offset, quantity, status in scenarios:
        material = create_material(system, sku=f"DEMO-{code}", unit="pza")
        material_id = material["id"]
        settings = system.client.patch(f"/replenishment/materials/{material_id}/settings", headers=admin,
            json={"coverage_days": 3, "manual_lead_days": 2, "reason": "Configuración del escenario de práctica"})
        assert settings.status_code == 200, settings.text

        movement = system.client.post("/inventory/movements", headers=keyed(admin), json={
            "material_id": material_id, "kind": "entrada", "quantity": str(stock), "unit": "pza",
            "reference": f"ENTRADA-{code}", "reason": "Saldo inicial ficticio de la práctica",
        })
        assert movement.status_code == 201, movement.text

        response = system.client.get(f"/replenishment/projections/{material_id}", headers=buyer,
                                     params={"horizon": 1})
        assert response.status_code == 200, response.text
        today = date.fromisoformat(response.json()["local_day"])
        if demand is not None:
            # La demanda del día en curso es cero. El consumo empieza mañana.
            forecast = input_for(today, material_id=material_id, quantities=["0"] + [str(demand)] * 29)
            published = system.client.post("/replenishment/forecasts", headers=admin, json=forecast)
            assert published.status_code == 201, published.text

        response = system.client.get("/replenishment/recommendations", headers=buyer,
            params={"horizon": 30, "material_id": material_id, "forecast_source": "simulation"})
        assert response.status_code == 200, response.text
        recommendation, = response.json()["recommendations"]
        deadline = (today + timedelta(days=offset)).isoformat() if offset is not None else None
        assert recommendation["priority"] == priority
        assert recommendation["purchase_deadline"] == deadline
        assert Decimal(recommendation["quantity"]) == quantity
        assert recommendation["status"] == status, recommendation
        print(f"{code} | {stock} | {demand} | {priority} | {deadline} | {quantity} | {status}")
