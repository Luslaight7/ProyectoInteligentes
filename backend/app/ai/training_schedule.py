"""Trabajo de entrenamiento independiente de la API y la cola de avisos."""

import argparse
from datetime import datetime, time
import json
from pathlib import Path
from time import sleep
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.daily_publication import run_daily_publication
from app.ai.reviewed_history import read_reviewed_history
from app.ai.weekly_training import train_series, write_once
from app.config import Settings
from app.database import make_engine
from app.replenishment.forecasts import LOCAL_ZONE

MEXICO_CITY = ZoneInfo(LOCAL_ZONE)
TRAINING_LOCK = 8701003


def run_due(db: Session, history: Path, registry: Path, schedule: time, *, now: datetime | None = None):
    now = db.scalar(select(func.clock_timestamp())) if now is None else now
    if now.utcoffset() is None:
        raise ValueError("El reloj de entrenamiento requiere zona horaria")
    local = now.astimezone(MEXICO_CITY)
    if local.weekday() != 6 or local.time() < schedule:
        return {"status": "fuera_de_horario"}
    cutoff = local.date()
    marker = registry / "weekly-runs" / f"{cutoff.isoformat()}.json"
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": TRAINING_LOCK}):
        return {"status": "ocupado"}
    if marker.exists():
        return {"status": "ya_ejecutado"}
    if not history.is_file():
        return {"status": "sin_historial"}
    series = read_reviewed_history(history, cutoff)
    if not series:
        return {"status": "sin_historial_disponible"}
    results = {f"{row.kind}/{row.code}": train_series(row, cutoff, registry) for row in series}
    result = {"status": "finalizado", "cutoff": cutoff.isoformat(), "series": results}
    write_once(marker, result)
    return result


def local_time(value: str) -> time:
    try:
        schedule = time.fromisoformat(value)
        if len(value) != 5 or schedule.tzinfo is not None or schedule.strftime("%H:%M") != value:
            raise ValueError
        return schedule
    except ValueError:
        raise argparse.ArgumentTypeError("Usa una hora local en formato HH:MM") from None


def main():
    parser = argparse.ArgumentParser(description="Reentrenamiento dominical y pronóstico diario de inventario")
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--at", type=local_time, default="02:00")
    parser.add_argument("--publish-at", type=local_time, default="06:00")
    parser.add_argument("--publisher", default="", help="Cuenta administrativa responsable del pronóstico diario")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    engine = make_engine(Settings())
    jobs = [("entrenamiento", run_due, (args.at,))]
    if args.publisher:
        jobs.append(("publicacion", run_daily_publication, (args.publish_at, args.publisher)))
    last_status = {}
    try:
        while True:
            failed = False
            for job, execute, options in jobs:
                try:
                    with Session(engine) as db:
                        result = execute(db, args.history, args.registry, *options)
                except (HTTPException, OSError, SQLAlchemyError, ValueError):
                    failed = True
                    result = {"status": "error", "detail": "Revisa el CSV, el registro y PostgreSQL."}
                if not args.watch or result != last_status.get(job):
                    print(json.dumps({"job": job, **result}, ensure_ascii=False), flush=True)
                last_status[job] = result
            if not args.watch:
                return int(failed)
            sleep(60)
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
