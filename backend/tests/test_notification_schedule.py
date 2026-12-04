"""Horarios de CDMX y un solo reporte agrupado tras reintentos."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.notifications.models import NotificationRun, RecheckRequest, ReportDelivery, RiskAlertDelivery
from app.notifications.schedule import TickResult, due_slots, run_due
from test_inventory import post
from test_notification_evaluation import scenario  # noqa: F401
from test_production_bom import create_material
from test_replenishment_forecasts import input_for


def utc(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


@pytest.mark.parametrize("now, expected", [
    (utc(1, 12, 59), ()),
    (utc(1, 13), ("evaluation",)),
    (utc(1, 15, 59), ("evaluation",)),
    (utc(1, 16), ("evaluation", "report")),
    (utc(2, 16), ("evaluation",)),
    (utc(3, 16), ("evaluation", "report")),
    (utc(4, 5, 59), ("evaluation", "report")),
    (utc(4, 6), ()),
])
def test_calendar_applies_local_hour_and_weekday(now, expected):
    assert due_slots(now) == expected


def test_schedule_processes_changes_and_never_repeats_daily_jobs_or_grouped_report(system, scenario):
    inventory, publish = scenario
    publish(100)
    other = create_material(system, sku="OTRO-REPORTE", unit="pza")["id"]
    headers = inventory[0]
    projection = system.client.get(f"/replenishment/projections/{other}", headers=headers, params={"horizon": 1})
    assert projection.status_code == 200, projection.text
    today = date.fromisoformat(projection.json()["local_day"])
    forecast = input_for(today, material_id=other, quantities=["0", "60", *(["0"] * 88)],
                         source="operational", quality="baseline", method="moving_average")
    added = system.client.post("/replenishment/forecasts", headers=headers, json=forecast)
    assert added.status_code == 201, added.text

    def run(now):
        with Session(system.engine) as db:
            return run_due(db, now=now)

    early = run(utc(1, 12))
    assert early.evaluated and early.processed_changes > 0
    assert run(utc(1, 12, 59)) == TickResult(False, 0, 0)
    assert run(utc(1, 13)) == TickResult(True, 0, 0)
    assert run(utc(1, 13, 1)) == TickResult(False, 0, 0)

    begin = Barrier(2)

    def report(_):
        begin.wait(timeout=5)
        return run(utc(1, 16, 5))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(report, range(2)))
    assert sorted(row.report_recipients for row in results) == [0, 2]
    assert not any(row.evaluated for row in results)
    with Session(system.engine) as db:
        report_run = db.scalars(select(NotificationRun).where(NotificationRun.kind == "report")).one()
        report_id = report_run.id
        assert len(report_run.payload["active_incidents"]) == 2
        assert len(report_run.payload["recommendations"]) == 2
        assert {row.recipient_id for row in db.scalars(select(ReportDelivery))} == {
            system.users["admin"], system.users["compras"],
        }
        assert db.scalar(select(func.count()).select_from(RiskAlertDelivery)) == 4
        assert db.scalar(select(func.count()).select_from(RecheckRequest)) == 0

    detail = system.client.get(f"/notifications/report/{report_id}", headers=system.headers("compras"))
    assert detail.status_code == 200, detail.text
    report_data = detail.json()
    assert {row["material_id"] for row in report_data["recommendations"]} == {inventory[1], other}
    assert set(report_data["materials"]) == {inventory[1], other}
    assert report_data["materials"][other]["sku"] == "OTRO-REPORTE"

    publish(500, simulation=True)
    assert run(utc(1, 16, 30)) == TickResult(False, 0, 0)
    publish(125)
    changed = run(utc(1, 16, 31))
    assert changed == TickResult(True, 0, 1)
    with Session(system.engine) as db:
        assert db.scalar(select(func.count()).select_from(RiskAlertDelivery)) == 6
        assert db.scalar(select(func.count()).select_from(NotificationRun)) == 2

    movement = post(system, inventory, quantity="125")
    assert movement.status_code == 201, movement.text
    assert run(utc(1, 16, 32)).evaluated
    assert run(utc(1, 16, 33)) == TickResult(False, 0, 0)
