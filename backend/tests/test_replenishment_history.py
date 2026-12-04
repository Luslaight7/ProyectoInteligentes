"""El stock de seguridad de la API usa meses y errores publicados en PostgreSQL."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent
from app.replenishment.policy import last_complete_months
from test_production_bom import create_material


def month_payload(month, **overrides):
    days = [{"quality": "observed", "actual_material_total": 100}]
    days.extend({"quality": "observed", "actual_material_total": 0}
                for _ in range(monthrange(month.year, month.month)[1] - 1))
    return {"publication_id": str(uuid4()), "unit": "pza", "month": month.isoformat(),
            "evidence_reference": "CIERRE-CONSUMO-DEMO", "days": days,
            "reason": "Cargar historial revisado en el esquema de prueba"} | overrides


def with_estimate(body, projected, *, training_delay=1):
    target = date.fromisoformat(body["month"])
    body["evaluation_reference"] = "EVALUACION-TEMPORAL-01"
    body["days"][0]["estimate"] = {
        "projected_material_total": projected, "issued_on": target.isoformat(),
        "trained_through": (target - timedelta(days=training_delay)).isoformat(),
    }
    return body


def test_current_reviewed_history_changes_the_operational_safety_stock(system):
    material = create_material(system, unit="pza")
    material_id = material["id"]
    headers = system.headers()
    base = f"/replenishment/materials/{material_id}"
    setup = system.client.patch(base + "/settings", headers=headers, json={
        "coverage_days": 3, "manual_lead_days": 4, "minimum_stock": 20, "reason": "Configurar reserva de prueba"})
    assert setup.status_code == 200, setup.text

    def recommendation():
        response = system.client.get("/replenishment/recommendations", headers=system.headers("compras"),
                                     params={"material_id": material_id, "horizon": 8})
        assert response.status_code == 200, response.text
        return date.fromisoformat(response.json()["local_day"]), response.json()["recommendations"][0]["safety"]

    def post(body, expected=201):
        result = system.client.post(base + "/history", headers=headers, json=body)
        assert result.status_code == expected, result.text
        return result

    today, initial = recommendation()
    months = last_complete_months(today)
    assert initial["eligible"] is False
    for month in months[:-1]:
        post(month_payload(month))
    assert recommendation()[1]["eligibility_reason"] == "incomplete_months"
    post(month_payload(months[-1]))

    _, minimum = recommendation()
    assert minimum["eligible"] and Decimal(minimum["monthly_cv"]) == 0
    assert Decimal(minimum["quantity"]) == 20 and minimum["dynamic"] is None
    assert "insufficient_forecast_errors" in minimum["warnings"]

    post(with_estimate(month_payload(months[-2]), 70))
    submitted = with_estimate(month_payload(months[-1]), 130)
    created = post(submitted)
    replayed = post(submitted, 200)
    assert replayed.json() == created.json() and replayed.headers["Idempotency-Replayed"] == "true"
    post(submitted | {"reason": "Cambiar datos de una clave usada"}, 409)
    _, dynamic = recommendation()
    assert dynamic["error_samples"] == 2 and Decimal(dynamic["error_sigma"]) == 30
    assert Decimal(dynamic["dynamic"]) == Decimal("76.8") and Decimal(dynamic["quantity"]) == 77

    correction = month_payload(months[-1])
    correction["days"][1] = {"quality": "censored"}
    corrected = post(correction)
    _, censored = recommendation()
    assert censored["eligible"] is False
    assert censored["eligibility_reason"] == "incomplete_months" and Decimal(censored["quantity"]) == 0
    with Session(system.engine) as db:
        audit = db.scalar(select(AuditEvent).where(AuditEvent.entity_id == UUID(corrected.json()["id"])))
        assert audit.before["id"] == submitted["publication_id"]
        assert audit.after["evidence_reference"] == correction["evidence_reference"]


def test_invalid_or_unreviewed_history_is_rejected(system):
    material_id = create_material(system, unit="pza")["id"]
    headers = system.headers()
    current = system.client.get(f"/replenishment/projections/{material_id}", headers=headers, params={"horizon": 1})
    today = date.fromisoformat(current.json()["local_day"])
    month = last_complete_months(today)[-1]
    path = f"/replenishment/materials/{material_id}/history"
    valid = month_payload(month)
    assert system.client.post(path, json=valid).status_code == 401
    for role in ("almacen", "produccion", "compras"):
        assert system.client.post(path, headers=system.headers(role), json=valid).status_code == 403
    for payload in (
        month_payload(today.replace(day=1)),
        month_payload(month, unit="kg"),
        month_payload(month, days=valid["days"][:-1]),
        month_payload(month, source="simulation"),
        with_estimate(month_payload(month), 90, training_delay=0),
    ):
        result = system.client.post(path, headers=headers, json=payload)
        assert result.status_code == 422, result.text
    for impossible in ({"quality": "missing", "actual_material_total": 0},
                       {"quality": "censored", "actual_material_total": 0},
                       {"quality": "observed", "actual_material_total": "0.5"}):
        invalid = month_payload(month)
        invalid["days"][0] = impossible
        result = system.client.post(path, headers=headers, json=invalid)
        assert result.status_code == 422, result.text
