"""Evaluador manual y programador local de notificaciones."""

import argparse
import json
import os
from dataclasses import asdict
from time import sleep

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import make_engine
from app.notifications.delivery import deliver_one, stage_deliveries
from app.notifications.evaluation import evaluate_incidents
from app.notifications.firebase import send_android
from app.notifications.firebase_auth import FirebaseAuthError, configured_firebase
from app.notifications.schedule import run_due


def watch(engine):
    firebase = None
    push_enabled = bool(os.getenv("FCM_PROJECT") or os.getenv("GOOGLE_APPLICATION_CREDENTIALS"))
    with httpx.Client() as client:
        while True:
            try:
                with Session(engine) as db:
                    result = run_due(db)
                if result.evaluated or result.report_recipients:
                    print(json.dumps(asdict(result)), flush=True)
            except SQLAlchemyError:
                print("No se pudo ejecutar el calendario. Se reintentará en 30 segundos.", flush=True)
            if push_enabled:
                try:
                    if firebase is None:
                        firebase = configured_firebase()
                    project, credentials = firebase
                    token = credentials.access_token()

                    def send(installation, notice, kind, ttl_seconds, target_type, *, material_count=None):
                        return send_android(client, project_id=project, access_token=token,
                                            installation_id=installation, notice_id=notice,
                                            kind=kind, ttl_seconds=ttl_seconds, target_type=target_type,
                                            material_count=material_count)

                    with Session(engine) as db:
                        stage_deliveries(db)
                        for _ in range(5):
                            if deliver_one(db, send) is None:
                                break
                except (FirebaseAuthError, SQLAlchemyError):
                    print("No se pudo procesar la cola Android. Se reintentará en 30 segundos.", flush=True)
            sleep(30)


def main():
    parser = argparse.ArgumentParser(description="Evaluación de notificaciones")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="Consultar el calendario y los cambios operativos")
    mode.add_argument("--check-firebase", action="store_true", help="Comprobar la autenticación con Google")
    args = parser.parse_args()
    if args.check_firebase:
        try:
            _, credentials = configured_firebase()
            credentials.access_token()
        except FirebaseAuthError as error:
            raise SystemExit(str(error)) from None
        print("Autenticación de Google correcta. No se envió ningún aviso.")
        return
    engine = make_engine(Settings())
    try:
        if args.watch:
            watch(engine)
            return
        with Session(engine) as db:
            result = evaluate_incidents(db)
    except SQLAlchemyError:
        raise SystemExit("No se pudo evaluar el riesgo. Revisa la conexión y la revisión de Alembic.") from None
    finally:
        engine.dispose()
    print(json.dumps(asdict(result), default=str))


if __name__ == "__main__":
    main()
