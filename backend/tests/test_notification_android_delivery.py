"""Vínculo autenticado y entrega idempotente con transporte Android de prueba."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.notifications.delivery import deliver_one, stage_deliveries
from app.notifications.evaluation import evaluate_incidents
from app.notifications.firebase import PushResult
from app.notifications.models import AndroidDelivery
from app.notifications.schedule import run_due
from test_notification_evaluation import scenario  # noqa: F401
from test_production_bom import create_material
from test_replenishment_forecasts import input_for

FID = "cInventarioPrueba_12345"


def register(system, headers, fid=FID):
    return system.client.put("/notifications/devices", headers=headers, json={"installation_id": fid})


def create_notices(system, scenario):
    _, publish = scenario
    publish(100)
    with Session(system.engine) as db:
        run_due(db, now=datetime(2026, 12, 1, 16, tzinfo=UTC))
        stage_deliveries(db)


def test_device_belongs_to_the_account_and_links_can_be_released(system):
    buyer, admin = system.headers("compras"), system.headers()
    assert register(system, {}).status_code == 401
    assert register(system, system.headers("almacen")).status_code == 403
    assert register(system, buyer, fid="no").status_code == 422
    mixed = system.client.put("/notifications/devices", headers=buyer,
                              json={"installation_id": FID, "registration_token": "test:token_de_compatibilidad_123"})
    assert mixed.status_code == 422
    initial = register(system, buyer)
    assert initial.status_code == 200, initial.text
    view = initial.json()
    assert set(view) == {"id", "registered_at"}
    assert register(system, buyer).json() == view
    assert register(system, admin).status_code == 409
    path = f"/notifications/devices/{view['id']}"
    assert system.client.delete(path, headers=admin).status_code == 404
    assert system.client.delete(path, headers=buyer).status_code == 204
    assert system.client.delete(path, headers=buyer).status_code == 204
    linked = register(system, admin)
    assert linked.status_code == 200 and linked.json()["id"] != view["id"]


@pytest.mark.parametrize("field,target,target_type", [
    ("installation_id", FID, "fid"),
    ("registration_token", "test-fcm:token_de_compatibilidad_123", "token"),
])
def test_only_registered_recipient_receives_each_notice_even_under_concurrency(
    system, scenario, field, target, target_type,
):
    response = system.client.put("/notifications/devices", headers=system.headers("compras"), json={field: target})
    assert response.status_code == 200, response.text
    create_notices(system, scenario)
    start = Barrier(2)
    calls = []

    def sender(installation, notice_id, kind, ttl, delivered_target_type):
        assert installation == target and delivered_target_type == target_type and 0 < ttl <= 3600
        calls.append((notice_id, kind))
        return PushResult("accepted", "projects/test/messages/1")

    def worker(_):
        with Session(system.engine) as db:
            start.wait(timeout=5)
            stage_deliveries(db)
            return deliver_one(db, sender)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(worker, range(2))) == ["accepted", "accepted"]
    with Session(system.engine) as db:
        stage_deliveries(db)
        assert deliver_one(db, sender) is None
        assert db.scalar(select(func.count()).select_from(AndroidDelivery)) == 2
    assert sorted(kind for _, kind in calls) == ["report", "risk"]
    assert len({notice for notice, _ in calls}) == 2


def test_seven_shortages_create_one_grouped_push_per_installation(system):
    buyer, admin = system.headers("compras"), system.headers()
    assert register(system, buyer).status_code == 200
    skus = [f"FALTANTE-{index}" for index in range(7)]
    for sku in skus:
        material = create_material(system, sku=sku, unit="pza")
        path = f"/replenishment/projections/{material['id']}"
        today = date.fromisoformat(system.client.get(path, headers=admin).json()["local_day"])
        forecast = input_for(today, material_id=material["id"], source="operational", quality="baseline",
                             method="moving_average", quantities=["0", "10", *(["0"] * 88)])
        assert system.client.post("/replenishment/forecasts", headers=admin, json=forecast).status_code == 201
    with Session(system.engine) as db:
        assert evaluate_incidents(db).opened == 7
        assert evaluate_incidents(db).opened == 0

    calls = []
    barrier = Barrier(2)

    def sender(target, notice, kind, ttl, target_type, *, material_count=None):
        assert target == FID and 0 < ttl <= 3600 and target_type == "fid"
        calls.append((str(notice), kind, material_count))
        return PushResult("accepted")

    def worker(_):
        with Session(system.engine) as db:
            barrier.wait(timeout=5)
            stage_deliveries(db)
            return deliver_one(db, sender)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(worker, range(2))).count("accepted") == 1
    (notice_id, kind, count), = calls
    assert (kind, count) == ("risk_group", 7)
    with Session(system.engine) as db:
        stage_deliveries(db)
        assert db.scalar(select(func.count()).select_from(AndroidDelivery)) == 1
        assert deliver_one(db, sender) is None

    (entry,) = system.client.get("/notifications", headers=buyer).json()
    assert (entry["id"], entry["kind"], entry["material_count"]) == (notice_id, "risk_group", 7)
    detail_path = f"/notifications/risk_group/{notice_id}"
    response = system.client.get(detail_path, headers=buyer)
    assert response.status_code == 200, response.text
    detail = response.json()
    assert {alert["sku"] for alert in detail["alerts"]} == set(skus)
    assert len(detail["recommendations"]) == 7
    assert system.client.get(detail_path, headers=system.headers("almacen")).status_code == 403
    assert system.client.post("/users", headers=admin, json={
        "username": "compras_nuevo", "password": system.password, "role": "COM",
    }).status_code == 201
    assert system.client.get(detail_path, headers=system.headers("compras_nuevo")).status_code == 404


def test_temporary_error_retries_and_logout_prevents_queued_push(system, scenario):
    buyer = system.headers("compras")
    assert register(system, buyer).status_code == 200
    create_notices(system, scenario)
    attempts = []

    def retry(*args):
        attempts.append(args)
        return PushResult("retryable", retry_after="120")

    def accepted(*args):
        attempts.append(args)
        return PushResult("accepted", "projects/test/messages/2")

    with Session(system.engine) as db:
        assert deliver_one(db, retry) == "pending"
        retried = db.scalars(select(AndroidDelivery).where(AndroidDelivery.attempts == 1)).one()
        assert 119 <= (retried.next_attempt_at - retried.attempted_at).total_seconds() <= 121
        db.execute(update(AndroidDelivery).where(AndroidDelivery.id == retried.id)
                   .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=5)))
        db.commit()
        assert deliver_one(db, accepted) == "accepted"
    assert attempts[0][:3] == attempts[1][:3]
    assert system.client.post("/auth/logout", headers=buyer).status_code == 204
    with Session(system.engine) as db:
        assert deliver_one(db, accepted) == "disabled"
        assert deliver_one(db, accepted) is None
    assert len(attempts) == 2


def test_ambiguous_or_interrupted_attempt_stays_uncertain(system, scenario):
    assert register(system, system.headers()).status_code == 200
    create_notices(system, scenario)
    with Session(system.engine) as db:
        assert deliver_one(db, lambda *_: PushResult("uncertain")) == "uncertain"
        interrupted = db.scalars(select(AndroidDelivery).where(AndroidDelivery.state == "pending")).one()
        interrupted.state = "sending"
        interrupted.attempts = 1
        interrupted.attempted_at = datetime.now(UTC) - timedelta(minutes=3)
        db.commit()
        stage_deliveries(db)
        assert deliver_one(db, lambda *_: pytest.fail("No reenviar una entrega incierta")) is None
        assert {row.state for row in db.scalars(select(AndroidDelivery))} == {"uncertain"}
