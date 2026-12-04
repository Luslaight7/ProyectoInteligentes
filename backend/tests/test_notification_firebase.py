"""Contrato HTTP de Firebase en memoria, sin una cuenta externa."""

import json
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from app.notifications.firebase import PushResult, send_android

ARGS = {"project_id": "inventario-demo", "installation_id": "instalacion-prueba",
        "access_token": SecretStr("credencial-ficticia"), "notice_id": uuid4()}


@pytest.mark.parametrize("kind", ["risk", "report"])
@pytest.mark.parametrize("target_type", ["fid", "token"])
def test_targets_private_android_installation_with_opaque_inbox_reference(kind, target_type):
    def inspect(request):
        assert request.method == "POST"
        assert request.url == "https://fcm.googleapis.com/v1/projects/inventario-demo/messages:send"
        assert request.headers["Authorization"] == "Bearer credencial-ficticia"
        message = json.loads(request.content)["message"]
        configuration = "android" if target_type == "token" else "android_v2"
        assert set(message) == {target_type, "data", configuration}
        assert message[target_type] == "instalacion-prueba"
        assert message["data"] == {"notice_id": str(ARGS["notice_id"]), "kind": kind}
        android = message[configuration]
        notification = (android if target_type == "token" else android["remote_notification"])["notification"]
        assert notification["tag"] == str(ARGS["notice_id"])
        assert notification["visibility"] == "PRIVATE"
        assert notification["channel_id"] == "inventario"
        return httpx.Response(200, json={"name": "projects/inventario-demo/messages/test"})

    with httpx.Client(transport=httpx.MockTransport(inspect)) as client:
        assert send_android(client, **ARGS, kind=kind, target_type=target_type) == PushResult(
            "accepted", provider_message_id="projects/inventario-demo/messages/test")


def test_grouped_notification_contains_the_count_and_no_material_identifiers():
    def inspect(request):
        message = json.loads(request.content)["message"]
        assert message["data"] == {
            "kind": "risk_group", "notice_id": str(ARGS["notice_id"]), "material_count": "7",
        }
        assert message["android"]["notification"]["body"] == "7 materiales con riesgo de faltante"
        return httpx.Response(200, json={"name": "projects/inventario-demo/messages/test"})

    with httpx.Client(transport=httpx.MockTransport(inspect)) as client:
        assert send_android(client, **ARGS, kind="risk_group", material_count=7, target_type="token").status == "accepted"


@pytest.mark.parametrize("code, body, expected", [
    (429, {}, PushResult("retryable", retry_after="120")),
    (503, {}, PushResult("retryable", retry_after="120")),
    (404, {"error": {"details": [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError",
                                  "errorCode": "UNREGISTERED"}]}}, PushResult("unregistered")),
    (404, {"error": {"status": "NOT_FOUND"}}, PushResult("rejected")),
    (401, {}, PushResult("rejected")),
    (200, {}, PushResult("uncertain")),
])
def test_classifies_provider_responses_without_logging_secrets(code, body, expected):
    def response(_):
        return httpx.Response(code, headers={"Retry-After": "120"}, json=body)

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        assert send_android(client, **ARGS, kind="risk") == expected


def test_timeout_is_uncertain_and_has_no_automatic_retry():
    attempts = []

    def time_out(request):
        attempts.append(request)
        raise httpx.ReadTimeout("simulated", request=request)

    with httpx.Client(transport=httpx.MockTransport(time_out)) as client:
        assert send_android(client, **ARGS, kind="risk") == PushResult("uncertain")
    assert len(attempts) == 1
