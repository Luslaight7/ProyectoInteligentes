"""Motor compartido y una sesión transaccional por solicitud."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import Settings


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })


def make_engine(settings: Settings, *, schema: str | None = None):
    options = {"connect_timeout": 5, "options": "-c statement_timeout=5000"}
    if schema is not None:
        # Usado por tests con nombre generado internamente, nunca por entrada HTTP.
        import re
        if not re.fullmatch(r"test_[0-9a-f]{32}", schema):
            raise ValueError("Esquema temporal de pruebas inválido")
        options["options"] += f" -c search_path={schema}"
    return create_engine(settings.database_url, pool_pre_ping=True,
                         hide_parameters=True, connect_args=options)


def get_db(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        try:
            yield session
        finally:
            # Si una operación falló antes de commit, nunca dejar cambios parciales.
            session.rollback()
