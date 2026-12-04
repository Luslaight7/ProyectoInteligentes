"""Publicaciones inmutables y separación de simulación y operación."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.registry import ForecastDay
from app.models import AuditEvent
from app.replenishment.forecasts import publication_from_days
from test_production_bom import create_bom, create_material, create_product
from test_production_plans import activate, keyed


def input_for(today, **changes):
    return {"publication_id": str(uuid4()), "source": "simulation", "cutoff_on": today.isoformat(),
            "unit": "pza", "quantities": ["0", "5"], "quality": "simulated", "method": "scenario",
            "reason": "Publicación para la práctica"} | changes


def test_simulation_is_opt_in_and_product_demand_uses_operational_plan(system):
    admin, buyer = system.headers(), system.headers("compras")
    material = create_material(system, unit="pza")
    product = create_product(system)
    bom = create_bom(system, product["id"], material, quantity="8").json()
    activate(system, product, bom)
    path = f"/replenishment/projections/{material['id']}"
    initial = system.client.get(path, params={"horizon": 2}, headers=buyer)
    today = date.fromisoformat(initial.json()["local_day"])
    tomorrow = today + timedelta(days=1)
    plan = system.client.post("/production-plans", headers=keyed(admin), json={
        "product_id": product["id"], "quantity": 2, "planned_on": tomorrow.isoformat(),
        "reason": "Confirmar un plan de dos unidades"})
    assert plan.status_code == 201, plan.text
    p = input_for(today, product_id=product["id"], quantities=["0", "3"])
    m = input_for(today, material_id=material["id"], quantities=["0", "5"])
    for item in (p, m):
        assert system.client.post("/replenishment/forecasts", headers=buyer, json=item).status_code == 403
        created = system.client.post("/replenishment/forecasts", headers=admin, json=item)
        assert created.status_code == 201, created.text
    normal = system.client.get(path, params={"horizon": 2}, headers=buyer).json()
    assert normal["forecast_sources"] == []
    assert Decimal(normal["projection"]["days"][1]["known_demand"]) == 16
    preview = system.client.get(path, params={"horizon": 2, "forecast_source": "simulation"}, headers=buyer).json()
    assert {item["publication_id"] for item in preview["forecast_sources"]} == {p["publication_id"], m["publication_id"]}
    assert Decimal(preview["projection"]["days"][1]["known_demand"]) == 29
    assert preview["projection"]["days"][1]["complete"] is True
    material_demand = preview["projection"]["days"][1]["known_demand"]
    print(f"Demanda calculada: 2 tableros del plan + 1 adicional, 8 tornillos por tablero, "
          f"5 de consumo directo = {material_demand} tornillos")


def test_newest_publication_replaces_old_slice_and_replay_has_one_audit(system):
    headers = system.headers()
    material = create_material(system, unit="pza")
    path = f"/replenishment/projections/{material['id']}"
    current = system.client.get(path, params={"horizon": 1}, headers=headers)
    today = date.fromisoformat(current.json()["local_day"])
    older = input_for(today - timedelta(days=1), material_id=material["id"],
                     source="operational", quality="baseline", method="moving_average",
                     quantities=["0", "1", "2"])
    latest = input_for(today, material_id=material["id"], source="operational",
                       quality="baseline", method="naive", quantities=["0"])
    for item in (older, latest):
        assert system.client.post("/replenishment/forecasts", headers=headers, json=item).status_code == 201
    repeated = system.client.post("/replenishment/forecasts", headers=headers, json=latest)
    assert repeated.status_code == 200 and repeated.headers["Idempotency-Replayed"] == "true"
    conflict = system.client.post("/replenishment/forecasts", headers=headers, json=latest | {"quantities": ["5"]})
    assert conflict.status_code == 409
    with Session(system.engine) as db:
        count = db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.entity_id == UUID(latest["publication_id"])))
        assert count == 1
    snapshot = system.client.get(path, params={"horizon": 2}, headers=headers).json()
    assert [item["publication_id"] for item in snapshot["forecast_sources"]] == [latest["publication_id"]]
    assert [item["complete"] for item in snapshot["projection"]["days"]] == [True, False]
    assert Decimal(snapshot["projection"]["days"][1]["known_demand"]) == 0


def test_registry_output_can_be_published_without_retyping_points(system):
    headers = system.headers()
    material = create_material(system, unit="pza")
    material_id = UUID(material["id"])
    path = f"/replenishment/projections/{material_id}"
    today = date.fromisoformat(system.client.get(path, params={"horizon": 1}, headers=headers).json()["local_day"])
    points = (
        ForecastDay(today, "direct/M27", "pza", 1, 0, "moving_average", None, None, today, "baseline"),
        ForecastDay(today + timedelta(days=1), "direct/M27", "pza", 2, 3.5,
                    "moving_average", None, None, today, "baseline"),
    )
    data = publication_from_days(points, publication_id=uuid4(), item_id=material_id,
                                 source="operational", reason="Cargar el resultado del motor")
    result = system.client.post("/replenishment/forecasts", headers=headers, json=data.model_dump(mode="json"))
    assert result.status_code == 201, result.text
    result = system.client.get(path, params={"horizon": 2}, headers=headers)
    assert Decimal(result.json()["projection"]["days"][1]["known_demand"]) == Decimal("3.5")
    future = input_for(today + timedelta(days=1), material_id=str(material_id))
    assert system.client.post("/replenishment/forecasts", headers=headers, json=future).status_code == 422
    invalid = input_for(today, material_id=str(material_id), source="operational")
    assert system.client.post("/replenishment/forecasts", headers=headers, json=invalid).status_code == 422
    wrong_unit = input_for(today, material_id=str(material_id), unit="kg")
    assert system.client.post("/replenishment/forecasts", headers=headers, json=wrong_unit).status_code == 422
