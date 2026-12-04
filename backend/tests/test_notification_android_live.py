"""Prueba voluntaria contra Firebase y un emulador dedicado."""

import os

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.notifications.delivery import deliver_one, stage_deliveries
from app.notifications.evaluation import evaluate_incidents
from app.notifications.firebase import send_android
from app.notifications.firebase_auth import configured_firebase
from app.notifications.models import RiskIncidentEvent
from test_notification_evaluation import scenario  # noqa: F401


def print_rejection(response):
    if response.is_success:
        return
    response.read()
    error = response.json().get("error", {})
    details = error.get("details", [])
    reasons = [item.get("reason") or item.get("errorCode") for item in details]
    fields = [entry.get("field") for item in details for entry in item.get("fieldViolations", [])]
    print(f"FCM HTTP {response.status_code}, estado={error.get('status')}, causas={reasons}, campos={fields}")


@pytest.mark.skipif(not os.getenv("INVENTARIO_ANDROID_SMOKE_TOKEN"),
                    reason="requiere un token de un emulador dedicado y una cuenta de Firebase")
def test_real_firebase_receives_one_isolated_notice(system, scenario):
    _, publish = scenario
    registration = system.client.put(
        "/notifications/devices", headers=system.headers("compras"),
        json={"registration_token": os.environ["INVENTARIO_ANDROID_SMOKE_TOKEN"]},
    )
    assert registration.status_code == 200, registration.text
    publish(100)
    project, credentials = configured_firebase()
    access_token = credentials.access_token()
    with Session(system.engine) as db, httpx.Client(event_hooks={"response": [print_rejection]}) as client:
        evaluation = evaluate_incidents(db)
        assert evaluation.opened == 1
        notice_id = db.scalars(select(RiskIncidentEvent.id)).one()
        stage_deliveries(db)

        def sender(target, notice, kind, ttl, target_type):
            return send_android(client, project_id=project, access_token=access_token,
                                installation_id=target, notice_id=notice, kind=kind,
                                ttl_seconds=ttl, target_type=target_type)

        assert deliver_one(db, sender) == "accepted"
        assert deliver_one(db, sender) is None
    print(f"SMOKE_NOTICE_ID={notice_id}")
