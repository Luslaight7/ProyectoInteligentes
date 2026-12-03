"""Credenciales de envío de vida corta para la API de Firebase."""

import os
from pathlib import Path

from google.auth.credentials import TokenState
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials
from pydantic import SecretStr

MESSAGING_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TOKEN_URI = "https://oauth2.googleapis.com/token"


class FirebaseAuthError(ValueError):
    """Error apto para mostrar sin rutas privadas ni datos de credenciales."""


class FirebaseCredentials:
    def __init__(self, path: Path):
        try:
            self.credentials = Credentials.from_service_account_file(
                str(path), scopes=[MESSAGING_SCOPE]).with_token_uri(TOKEN_URI)
        except (GoogleAuthError, OSError, ValueError, TypeError):
            raise FirebaseAuthError("No se pudo leer la clave de la cuenta de servicio.") from None
        self.request = Request()

    def access_token(self) -> SecretStr:
        if self.credentials.token_state is not TokenState.FRESH:
            try:
                self.credentials.refresh(self.request)
            except GoogleAuthError:
                raise FirebaseAuthError("Google rechazó la autenticación o no respondió.") from None
        if not self.credentials.token:
            raise FirebaseAuthError("Google no devolvió una credencial de acceso.")
        return SecretStr(self.credentials.token)


def configured_firebase() -> tuple[str, FirebaseCredentials]:
    project = os.getenv("FCM_PROJECT", "").strip()
    path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if not project or not path:
        raise FirebaseAuthError("Configura el proyecto de Firebase y el archivo de credenciales.")
    return project, FirebaseCredentials(Path(path))
