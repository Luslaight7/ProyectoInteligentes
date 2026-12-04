"""Consultas reales de bandeja, con asignación personal y roles vigentes."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.notifications.schedule import run_due
from test_notification_evaluation import scenario  # noqa: F401


def test_inbox_displays_only_delivered_items_and_preserves_recommendation_access(system, scenario):
    inventory, publish = scenario
    publish(100)
    with Session(system.engine) as db:
        result = run_due(db, now=datetime(2026, 12, 1, 16, tzinfo=timezone.utc))
        assert result.report_recipients == 2

    client = system.client
    admin, buyer = inventory[0], system.headers("compras")
    listing = client.get("/notifications", headers=admin)
    assert listing.status_code == 200, listing.text
    items = listing.json()
    assert len(items) == 2
    assert {item["kind"] for item in items} == {"risk", "report"}
    assert all(set(item) == {"id", "kind", "evaluated_at"} for item in items)
    assert client.get("/notifications", headers=buyer).json() == items
    assert client.get("/notifications", headers=admin, params={"limit": 1, "offset": 1}).json() == items[1:]
    assert client.get("/notifications", headers=admin, params={"limit": 0}).status_code == 422

    risk_id = next(item["id"] for item in items if item["kind"] == "risk")
    report_id = next(item["id"] for item in items if item["kind"] == "report")
    risk_url = f"/notifications/risk/{risk_id}"
    report_url = f"/notifications/report/{report_id}"
    risk = client.get(risk_url, headers=buyer)
    assert risk.status_code == 200, risk.text
    alert = risk.json()
    assert alert["shortage_quantity"] == "100"
    assert alert["material_id"] == inventory[1] and alert["closed_at"] is None
    assert alert["action"] == "open" and alert["reasons"] == ["new_shortage"]
    report = client.get(report_url, headers=admin)
    assert report.status_code == 200, report.text
    payload = report.json()
    assert payload["active_incidents"] == [{"incident_id": alert["incident_id"], "material_id": inventory[1]}]
    assert payload["recommendations"][0]["material_id"] == inventory[1]
    assert payload["materials"][inventory[1]]["sku"] == alert["sku"]
    assert payload["materials"][inventory[1]]["name"]
    assert client.get(f"/notifications/report/{risk_id}", headers=admin).status_code == 404
    assert client.get(f"/notifications/risk/{uuid4()}", headers=admin).status_code == 404

    for path in ("/notifications", risk_url, report_url):
        assert client.get(path).status_code == 401
    for role in ("almacen", "produccion"):
        headers = system.headers(role)
        for path in ("/notifications", risk_url, report_url):
            assert client.get(path, headers=headers).status_code == 403
        assert client.get("/replenishment/recommendations", headers=headers, params={"horizon": 2}).status_code == 200

    # Una cuenta del mismo rol incorporada después carece de esas dos entregas históricas.
    created = client.post("/users", headers=admin, json={
        "username": "compras_nuevo", "password": system.password, "role": "COM"})
    assert created.status_code == 201, created.text
    new_buyer = system.headers("compras_nuevo")
    assert client.get("/notifications", headers=new_buyer).json() == []
    assert client.get(risk_url, headers=new_buyer).status_code == 404
    assert client.get(report_url, headers=new_buyer).status_code == 404
