"""Firma y renovación OAuth de Firebase con una clave de prueba."""

import json
from urllib.parse import parse_qs

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from app.notifications.firebase_auth import FirebaseAuthError, FirebaseCredentials, MESSAGING_SCOPE, TOKEN_URI, configured_firebase


def test_refreshes_service_account_token_with_only_the_messaging_scope(tmp_path):
    signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "auth.json"
    path.write_text(json.dumps({
        "type": "service_account",
        "project_id": "inventario-prueba",
        "client_email": "inventario-demo@example.invalid",
        "token_uri": TOKEN_URI,
        "private_key": signer.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()).decode(),
    }), encoding="utf8")
    credentials = FirebaseCredentials(path)
    requests = []

    def simulated_google(url, method, body, headers, **kwargs):
        requests.append(url)
        assert url == TOKEN_URI and method == "POST"
        claims = jwt.decode(parse_qs(body.decode())["assertion"][0], signer.public_key(),
                            algorithms=["RS256"], audience=TOKEN_URI)
        assert claims["scope"] == MESSAGING_SCOPE
        assert claims["iss"] == "inventario-demo@example.invalid"

        class Response:
            status = 200
            data = b'{"access_token":"token-ficticio","expires_in":3600}'

        return Response()

    credentials.request = simulated_google
    token = credentials.access_token()
    assert token.get_secret_value() == "token-ficticio"
    assert "token-ficticio" not in str(token)
    assert credentials.access_token() == token and requests == [TOKEN_URI]


def test_bad_file_and_missing_configuration_hide_sensitive_input(tmp_path, monkeypatch):
    malformed = tmp_path / "credencial-privada.json"
    malformed.write_text('{"hidden": "contenido-ficticio"}', encoding="utf8")
    with pytest.raises(FirebaseAuthError, match="No se pudo leer") as error:
        FirebaseCredentials(malformed)
    assert "credencial-privada" not in str(error.value) and "contenido-ficticio" not in str(error.value)
    monkeypatch.delenv("FCM_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    with pytest.raises(FirebaseAuthError, match="Configura el proyecto"):
        configured_firebase()
