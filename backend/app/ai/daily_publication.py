"""Publicación operativa diaria de versiones del registro de IA."""

from datetime import datetime, time
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.ai.baselines import MAX_HORIZON
from app.ai.registry import forecast
from app.ai.reviewed_history import read_reviewed_history
from app.materials.models import Material
from app.models import Role, User
from app.production.models import FinishedProduct
from app.replenishment.forecasts import LOCAL_ZONE, lock_forecast_stream, publication_from_days, stage_publication
from app.replenishment.models import ForecastPublication

PUBLICATION_LOCK = 8701004
MEXICO_CITY = ZoneInfo(LOCAL_ZONE)


def run_daily_publication(db: Session, history: Path, registry: Path, schedule: time,
                          publisher: str, *, now: datetime | None = None) -> dict:
    now = db.scalar(select(func.clock_timestamp())) if now is None else now
    if now.utcoffset() is None:
        raise ValueError("El reloj de publicación requiere zona horaria")
    local = now.astimezone(MEXICO_CITY)
    if local.time() < schedule:
        return {"status": "fuera_de_horario"}
    if not history.is_file():
        return {"status": "sin_historial"}
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": PUBLICATION_LOCK}):
        return {"status": "ocupado"}

    actor = db.scalar(select(User).where(User.username == publisher, User.role == Role.ADM, User.is_active)
                      .with_for_update(read=True))
    if actor is None:
        return {"status": "administrador_no_disponible"}
    cutoff = local.date()
    series = read_reviewed_history(history, cutoff)
    if not series:
        return {"status": "sin_historial_disponible"}
    products = {obj.sku: obj for obj in db.scalars(select(FinishedProduct).where(FinishedProduct.is_active))}
    materials = {obj.sku: obj for obj in db.scalars(select(Material).where(Material.is_active))}
    correlation = str(uuid4())
    results = {}
    for row in series:
        key = f"{row.kind}/{row.code}"
        item = (products if row.kind == "product" else materials).get(row.code)
        if item is None or (row.kind == "direct" and row.unit != item.unit.value):
            results[key] = "catalogo_incompatible"
            continue
        lock_forecast_stream(db, item_id=item.id, source="operational", cutoff=cutoff)
        item_column = ForecastPublication.product_id if row.kind == "product" else ForecastPublication.material_id
        existing = db.scalar(select(ForecastPublication.id).where(item_column == item.id,
            ForecastPublication.source == "operational", ForecastPublication.cutoff_on == cutoff).limit(1))
        if existing is not None:
            results[key] = "ya_publicado"
            continue
        publication_id = uuid5(NAMESPACE_URL, f"inventario-inteligente/forecast/{row.kind}/{item.id}/{cutoff}")
        points = forecast(row, cutoff, MAX_HORIZON, registry)
        data = publication_from_days(points, publication_id=publication_id, item_id=item.id,
                                     source="operational", reason="Pronóstico diario automático")
        reference, _ = stage_publication(db, actor, data, correlation,
                                         operation="replenishment.forecast.scheduled")
        results[key] = reference.quality
    db.commit()
    return {"status": "finalizado", "cutoff": cutoff.isoformat(), "series": results}
