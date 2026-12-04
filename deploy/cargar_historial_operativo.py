"""Incorpora a la operación local el historial de trabajo aprobado."""

import csv
from collections import Counter
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.accounts import audit, recheck_admin
from app.ai.daily_publication import MEXICO_CITY
from app.ai.registry import forecast
from app.ai.reviewed_history import FIELDS, read_reviewed_history
from app.ai.training_schedule import run_due
from app.config import Settings
from app.database import make_engine
from app.inventory.models import StockMovement
from app.inventory.schemas import MovementCreate
from app.inventory.service import record_movement
from app.materials.models import Material, Unit
from app.materials.routes import snapshot
from app.models import Role, User
from app.production.models import BomLine, BomVersion, FinishedProduct
from app.production.routes import bom_snapshot
from app.replenishment.forecasts import lock_forecast_stream, publication_from_days, stage_publication
from app.replenishment.models import ForecastPublication, ReplenishmentSettings
from app.replenishment.snapshot import read_snapshot

PARTS = (
    ("CON-2P-01", "Conector eléctrico de 2 polos", 10, 10),
    ("TER-OJ-M6", "Terminal de ojal M6", 20, 10),
    ("FUS-10A", "Fusible de 10 A", 30, 10),
    ("PRE-M20", "Prensaestopa M20", 70, 10),
    ("ABR-NYL-200", "Abrazadera de nylon de 200 mm", 110, 10),
    ("ARA-M6", "Arandela plana M6", 140, 10),
    ("TOR-TAB-M6", "Tornillo M6 para tablero de control", 1400, 5),
)
PRODUCT = "TAB-CTRL-01"
REASON = "Historial de trabajo adoptado para el abastecimiento operativo local"


def key(kind, code):
    return uuid5(NAMESPACE_URL, f"inventario-escenario-abastecimiento/{kind}/{code}")


def prepare_catalog(db, actor, correlation, now):
    materials = {}
    for sku, name, _, _ in PARTS:
        material = db.scalar(select(Material).where(Material.sku == sku))
        if material is not None and material.id != key("material", sku):
            raise SystemExit(f"El código {sku} ya pertenece a otro material.")
        if material is None:
            material = Material(id=key("material", sku), sku=sku, name=name, unit=Unit.pza)
            db.add(material)
            db.flush()
            db.add(ReplenishmentSettings(material_id=material.id, coverage_days=7, manual_lead_days=2))
            audit(db, actor, "materials.create", material.id, REASON, correlation, after=snapshot(material))
            audit(db, actor, "replenishment.settings.updated", material.id, REASON, correlation,
                  after={"coverage_days": 7, "manual_lead_days": 2})
        materials[sku] = material

    product = db.scalar(select(FinishedProduct).where(FinishedProduct.sku == PRODUCT))
    if product is not None and product.id != key("product", PRODUCT):
        raise SystemExit(f"El código {PRODUCT} ya pertenece a otro producto.")
    if product is None:
        product = FinishedProduct(id=key("product", PRODUCT), sku=PRODUCT, name="Tablero de control")
        db.add(product)
        db.flush()
        audit(db, actor, "products.create", product.id, REASON, correlation,
              after={"sku": product.sku, "name": product.name, "is_active": True})
        bom = BomVersion(product_id=product.id, version_number=1, created_by=actor.id)
        bom.lines = [BomLine(material_id=materials["TOR-TAB-M6"].id, quantity=8, unit=Unit.pza)]
        db.add(bom)
        db.flush()
        bom.sealed_at = now
        db.flush()
        audit(db, actor, "bom.create", bom.id, REASON, correlation, after=bom_snapshot(bom))
        bom.is_active, bom.activated_by, bom.activated_at = True, actor.id, now
        audit(db, actor, "bom.activate", bom.id, REASON, correlation,
              before={"active_version_id": None}, after={"active_version_id": str(bom.id)})
    db.commit()
    return {sku: material.id for sku, material in materials.items()} | {PRODUCT: product.id}


def main():
    engine = make_engine(Settings())
    with Session(engine) as db:
        if db.scalar(text("SELECT current_database()")) != "inventario":
            raise SystemExit("Esta carga solo se ejecuta en la base local inventario.")
        actor = db.scalar(select(User).where(User.username == "admincompras", User.role == Role.ADM, User.is_active))
        if actor is None:
            raise SystemExit("Se requiere la cuenta local activa admincompras.")
        now = db.scalar(select(func.clock_timestamp()))
        today = now.astimezone(MEXICO_CITY).date()
        sunday = today - timedelta(days=(today.weekday() + 1) % 7)
        correlation = str(key("importación", today.isoformat()))
        with TemporaryDirectory() as directory:
            archive = Path("/tmp/historial-abastecimiento.csv")
            product_only = Path(directory) / "producto.csv"
            registry = Path(directory) / "modelos"
            series = read_reviewed_history(archive, today)
            if {(row.kind, row.code) for row in series} != (
                {("product", PRODUCT)} | {("direct", sku) for sku, _, _, _ in PARTS}
            ):
                raise SystemExit("El archivo no coincide con los códigos del historial de trabajo aprobado.")
            with archive.open(encoding="utf-8-sig", newline="") as source, product_only.open(
                "w", encoding="utf-8", newline=""
            ) as target:
                writer = csv.DictWriter(target, FIELDS)
                writer.writeheader()
                writer.writerows(row for row in csv.DictReader(source) if row["kind"] == "product")
            trained = run_due(db, product_only, registry, time(2),
                              now=datetime.combine(sunday, time(2), MEXICO_CITY))
            if trained.get("series", {}).get(f"product/{PRODUCT}") != "gradient_regression/recursive":
                raise SystemExit(f"El entrenamiento no obtuvo el modelo esperado: {trained}")
            recheck_admin(db, actor, lock=True)
            ids = prepare_catalog(db, actor, correlation, now.astimezone(UTC))
            for sku, _, quantity, _ in PARTS:
                movement_key = key("entrada", sku)
                if db.scalar(select(StockMovement.id).where(StockMovement.idempotency_key == movement_key)) is None:
                    record_movement(db, actor, MovementCreate(material_id=ids[sku], kind="entrada",
                        unit="pza", quantity=str(quantity), reference=f"INICIAL-{sku}", reason=REASON),
                        movement_key, correlation)
            recheck_admin(db, actor, lock=True)
            for row in series:
                item_id = ids[row.code]
                lock_forecast_stream(db, item_id=item_id, source="operational", cutoff=today)
                item_column = ForecastPublication.product_id if row.kind == "product" else ForecastPublication.material_id
                if db.scalar(select(ForecastPublication.id).where(
                    item_column == item_id, ForecastPublication.source == "operational",
                    ForecastPublication.cutoff_on == today,
                ).limit(1)) is not None:
                    continue
                points = forecast(row, today, 90, registry)
                data = publication_from_days(points,
                    publication_id=key("pronóstico-operativo", f"{row.kind}/{row.code}/{today}"),
                    item_id=item_id, source="operational", reason=REASON)
                stage_publication(db, actor, data, correlation)
            db.commit()
        current = read_snapshot(db, 90)
        material_ids = {str(ids[sku]) for sku, _, _, _ in PARTS}
        priorities = Counter(row.priority for row in current.recommendations if row.material_id in material_ids)
        print(f"{len(PARTS)} materiales, {min(len(row.observations) for row in series)} días por serie, "
              f"prioridades operativas {dict(priorities)}.")


if __name__ == "__main__":
    main()
