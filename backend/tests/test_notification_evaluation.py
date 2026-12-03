"""Persistencia, destinatarios y exclusión mutua bajo PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.notifications.evaluation import evaluate_incidents
from app.notifications.models import RiskAlertDelivery, RiskIncident, RiskIncidentEvent
from test_inventory import post
from test_production_bom import create_material
from test_replenishment_forecasts import input_for


@pytest.fixture
def scenario(system):
    material = create_material(system, unit="pza")
    inventory = system.headers(), material["id"]
    response = system.client.get(f"/replenishment/projections/{material['id']}",
                                 headers=inventory[0], params={"horizon": 1})
    assert response.status_code == 200, response.text
    today = date.fromisoformat(response.json()["local_day"])

    def publish(quantity, *, simulation=False):
        metadata = {} if simulation else {"source": "operational", "quality": "baseline", "method": "moving_average"}
        forecast = input_for(today, material_id=material["id"], quantities=["0", str(quantity), *(["0"] * 88)],
                             **metadata)
        result = system.client.post("/replenishment/forecasts", headers=inventory[0], json=forecast)
        assert result.status_code == 201, result.text

    return inventory, publish


def evaluate(system):
    with Session(system.engine) as db:
        return evaluate_incidents(db)


def test_concurrent_evaluations_use_one_incident_and_compare_with_last_notice(system, scenario):
    inventory, publish = scenario
    publish(300, simulation=True)
    assert evaluate(system).opened == 0
    publish(100)
    start = Barrier(2)

    def run(_):
        start.wait(timeout=5)
        return evaluate(system)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert sorted((result.opened, result.queued) for result in results) == [(0, 0), (1, 2)]

    with Session(system.engine) as db:
        incident_id = db.scalars(select(RiskIncident.id)).one()
        event = db.scalars(select(RiskIncidentEvent)).one()
        assert event.incident_id == incident_id and event.shortage_quantity == Decimal(100)
        recipients = set(db.scalars(select(RiskAlertDelivery.recipient_id)))
        assert recipients == {system.users["admin"], system.users["compras"]}

    publish(110)
    assert evaluate(system).queued == 0
    publish(125)
    result = evaluate(system)
    assert (result.escalated, result.queued) == (1, 2)
    assert evaluate(system).queued == 0

    entry = post(system, inventory, quantity="125")
    assert entry.status_code == 201, entry.text
    result = evaluate(system)
    assert (result.closed, result.queued) == (1, 0)
    exit_ = post(system, inventory, kind="salida", quantity="125", reference="CONSUMO-INCIDENTE")
    assert exit_.status_code == 201, exit_.text
    assert evaluate(system).opened == 1
    with Session(system.engine) as db:
        incidents = db.scalars(select(RiskIncident)).all()
        assert len(incidents) == 2
        active, = (incident for incident in incidents if incident.closed_at is None)
        assert active.id != incident_id
        events = db.scalars(select(RiskIncidentEvent).where(RiskIncidentEvent.incident_id == incident_id)
                            .order_by(RiskIncidentEvent.sequence)).all()
        assert [(event.sequence, event.action) for event in events] == [(1, "open"), (2, "escalate"), (3, "close")]
        assert events[1].reasons == ["larger_shortage"]
        assert db.scalar(select(func.count()).select_from(RiskAlertDelivery)) == 6
        with pytest.raises(IntegrityError):
            db.add(RiskIncident(material_id=active.material_id, opened_at=active.opened_at))
            db.commit()


def test_failed_notification_rolls_back_incident_and_retries_once(system, scenario):
    _, publish = scenario
    publish(100)
    with system.engine.begin() as connection:
        connection.execute(text("""
            CREATE FUNCTION reject_test_alert() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'test delivery failure'; END; $$;
            CREATE TRIGGER reject_test_alert BEFORE INSERT ON risk_alert_deliveries
                FOR EACH ROW EXECUTE FUNCTION reject_test_alert();
        """))
    with pytest.raises(SQLAlchemyError):
        evaluate(system)
    with system.engine.begin() as connection:
        for table in (RiskIncident, RiskIncidentEvent, RiskAlertDelivery):
            assert connection.scalar(select(func.count()).select_from(table)) == 0
        connection.execute(text("DROP TRIGGER reject_test_alert ON risk_alert_deliveries"))
    result = evaluate(system)
    assert (result.opened, result.queued) == (1, 2)
    assert evaluate(system).queued == 0
