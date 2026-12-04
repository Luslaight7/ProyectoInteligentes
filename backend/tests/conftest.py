"""Cada prueba tiene un esquema PostgreSQL propio: nunca se limpia public."""

from dataclasses import dataclass, field
from uuid import uuid4
import secrets

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.accounts import bootstrap_admin, new_user
from app.config import Settings
from app.database import make_engine
from app.main import create_app
from app.models import Role
from app.schemas import UserCreate


def migrate(engine, revision="head", *, downgrade=False):
    config = Config("alembic.ini")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        (command.downgrade if downgrade else command.upgrade)(config, revision)


@pytest.fixture
def settings():
    # Solo los datos de conexión se heredan; la clave de tokens de tests es distinta.
    return Settings().model_copy(update={"jwt_secret": SecretStr(secrets.token_hex(32))})


@pytest.fixture
def temporary_engine(settings):
    schema = "test_" + uuid4().hex
    admin_engine = make_engine(settings)
    engine = make_engine(settings, schema=schema)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        yield engine
    finally:
        engine.dispose()
        # Nombre generado aquí y validado por make_engine: solo artefacto de este test.
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


@pytest.fixture
def engine(temporary_engine):
    migrate(temporary_engine)
    return temporary_engine


@dataclass
class System:
    client: TestClient
    engine: object
    settings: Settings
    password: str = field(repr=False)
    users: dict

    def login(self, username="admin"):
        response = self.client.post("/auth/login", json={"username": username, "password": self.password})
        assert response.status_code == 200
        return response.json()["access_token"]

    def headers(self, username="admin"):
        return {"Authorization": "Bearer " + self.login(username)}


@pytest.fixture
def system(engine, settings):
    password = secrets.token_urlsafe(24)
    users = {}
    with Session(engine, expire_on_commit=False) as db:
        admin = bootstrap_admin(db, UserCreate(username="admin", password=password, role=Role.ADM))
        users["admin"] = admin.id
        for name, role in [("compras", Role.COM), ("almacen", Role.ALM), ("produccion", Role.PRO)]:
            users[name] = new_user(db, UserCreate(username=name, password=password, role=role)).id
        db.commit()
    with TestClient(create_app(settings, engine=engine)) as client:
        yield System(client, engine, settings, password, users)
