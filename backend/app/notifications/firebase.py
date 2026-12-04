"""Transporte HTTP v1 de avisos Android mediante Firebase Cloud Messaging."""

from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from pydantic import SecretStr

PushKind = Literal["risk", "risk_group", "report"]
TargetType = Literal["fid", "token"]
PushStatus = Literal["accepted", "unregistered", "retryable", "rejected", "uncertain"]

MESSAGES: dict[PushKind, str] = {
    "risk": "Hay un aviso de abastecimiento. Abre la aplicación para consultarlo.",
    "risk_group": "Hay materiales con riesgo de faltante. Abre la aplicación para consultarlos.",
    "report": "Tu reporte de abastecimiento está disponible en la aplicación.",
}


@dataclass(frozen=True)
class PushResult:
    status: PushStatus
    provider_message_id: str | None = None
    retry_after: str | None = None


def fcm_error_code(payload: dict) -> str | None:
    details = payload.get("error", {}).get("details", [])
    for item in details:
        if item.get("@type") == "type.googleapis.com/google.firebase.fcm.v1.FcmError":
            return item.get("errorCode")
    return None


def send_android(client: httpx.Client, *, project_id: str, access_token: SecretStr, installation_id: str,
                 notice_id: UUID, kind: PushKind, ttl_seconds: int = 3600, target_type: TargetType = "fid",
                 material_count: int | None = None) -> PushResult:
    url = f"https://fcm.googleapis.com/v1/projects/{quote(project_id, safe='')}/messages:send"
    notification = {
        "title": "Inventario Inteligente",
        "body": MESSAGES[kind],
        "tag": str(notice_id),
        "visibility": "PRIVATE",
        "channel_id": "inventario",
    }
    message = {
        target_type: installation_id,
        "data": {"kind": kind, "notice_id": str(notice_id)},
    }
    if kind == "risk_group" and material_count is not None and material_count > 1:
        notification["body"] = f"{material_count} materiales con riesgo de faltante"
        message["data"]["material_count"] = str(material_count)
    if target_type == "token":
        message["android"] = {
            "ttl": f"{ttl_seconds}s",
            "priority": "high",
            "notification": notification,
        }
    else:
        message["android_v2"] = {
            "ttl": f"{ttl_seconds}s",
            "remote_notification": {"notification": notification},
        }
    try:
        response = client.post(url, json={"message": message}, headers={
            "Authorization": f"Bearer {access_token.get_secret_value()}",
        }, timeout=10, follow_redirects=False)
    except httpx.RequestError:
        # Una respuesta perdida puede corresponder a un mensaje ya aceptado en Firebase.
        return PushResult("uncertain")
    if response.status_code in (429, 500, 503):
        return PushResult("retryable", retry_after=response.headers.get("Retry-After"))
    if not response.is_success and response.status_code != 404:
        return PushResult("rejected")
    try:
        payload = response.json()
        if response.is_success:
            message_id = payload.get("name")
            if isinstance(message_id, str) and message_id:
                return PushResult("accepted", provider_message_id=message_id)
            return PushResult("uncertain")
        return PushResult("unregistered" if fcm_error_code(payload) == "UNREGISTERED" else "rejected")
    except (ValueError, AttributeError, TypeError):
        return PushResult("uncertain" if response.is_success else "rejected")
