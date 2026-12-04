"""Alta inicial interactiva: python -m app.cli bootstrap-admin."""

import argparse
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.accounts import bootstrap_admin
from app.config import Settings
from app.database import make_engine
from app.models import Role
from app.schemas import UserCreate


def main():
    parser = argparse.ArgumentParser(description="Administración local de Inventario Inteligente")
    parser.add_argument("command", choices=["bootstrap-admin"])
    parser.parse_args()
    username = input("Usuario administrador (minúsculas, 3–32 caracteres): ").strip()
    password = getpass("Contraseña (12–128 caracteres; no se muestra): ")
    if password != getpass("Repetir contraseña: "):
        raise SystemExit("Las contraseñas no coinciden; no se creó usuario")
    try:
        data = UserCreate(username=username, password=password, role=Role.ADM)
        engine = make_engine(Settings())
        try:
            with Session(engine, expire_on_commit=False) as db:
                bootstrap_admin(db, data)
        finally:
            engine.dispose()
    except ValidationError:
        raise SystemExit("Configuración o datos inválidos; revisar formato y longitud, sin mostrar secretos") from None
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    except SQLAlchemyError:
        raise SystemExit("No se pudo completar el alta; revisar conexión y migraciones") from None
    print("Administrador creado. Iniciar sesión mediante /auth/login.")


if __name__ == "__main__":
    main()
