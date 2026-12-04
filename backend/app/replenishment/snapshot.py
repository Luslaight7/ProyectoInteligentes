"""Lee un corte coherente de inventario, planes y compras en PostgreSQL."""

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Date, cast, func, select, text
from sqlalchemy.orm import Session, selectinload

from app.inventory.models import StockBalance, StockMovement
from app.materials.models import Material
from app.production.models import BomVersion, FinishedProduct, PlanStatus, ProductionPlan
from app.purchasing.models import GoodsReceipt, PurchaseLine, PurchaseOrder, ReplacementAgreement
from app.purchasing.models import ReplacementReceipt, SupplierReturn
from app.replenishment.demand import ZERO, Bom, ConfirmedPlan, DemandDay, IntradayActivity, reconcile
from app.replenishment.forecasts import LOCAL_ZONE, ForecastReference, ForecastSource, forecasts_at_cut
from app.replenishment.history import history_at_cut
from app.replenishment.models import ReplenishmentSettings
from app.replenishment.policy import DEFAULT_Z, CompletedDelivery, MaterialSettings, lead_time, safety_stock
from app.replenishment.projection import PendingReceipt, Projection, project
from app.replenishment.recommendations import Recommendation, recommend

@dataclass(frozen=True)
class Snapshot:
    as_of: datetime
    local_day: date
    demand: tuple[DemandDay, ...]
    projection: Projection
    recommendations: tuple[Recommendation, ...]
    overdue_plan_ids: tuple[str, ...]
    forecast_sources: tuple[ForecastReference, ...]


def settings_for(record: ReplenishmentSettings | None) -> MaterialSettings:
    if record is None:
        return MaterialSettings()
    return MaterialSettings(record.coverage_days, record.manual_lead_days, record.minimum_stock,
                            record.z if record.z is not None else DEFAULT_Z)


def bom_snapshot(row):
    return Bom(str(row.id), str(row.product_id), {str(part.material_id): part.quantity for part in row.lines})


def production_at_cut(db, first, last):
    scope = (PlanStatus.planned, PlanStatus.in_progress)
    rows = db.scalars(select(ProductionPlan).where(ProductionPlan.status.in_(scope),
                     ProductionPlan.planned_on <= last).order_by(ProductionPlan.planned_on, ProductionPlan.id)).all()
    current = [row for row in rows if row.planned_on >= first]
    overdue = tuple(str(row.id) for row in rows if row.planned_on < first)
    product_ids = {row.product_id for row in current}
    product_ids.update(db.scalars(select(FinishedProduct.id).where(FinishedProduct.is_active)).all())
    active = dict.fromkeys((str(item) for item in product_ids))
    bom_ids = {row.bom_version_id for row in current}
    versions = db.scalars(select(BomVersion).options(selectinload(BomVersion.lines)).where(
        (BomVersion.is_active.is_(True) & BomVersion.product_id.in_(product_ids)) | BomVersion.id.in_(bom_ids)
    )).all()
    by_id = {}
    for row in versions:
        by_id[row.id] = bom_snapshot(row)
        if row.is_active and row.sealed_at is not None:
            active[str(row.product_id)] = by_id[row.id]

    consumption = defaultdict(dict)
    for plan_id, material_id, quantity in db.execute(select(
        StockMovement.production_plan_id, StockMovement.material_id, func.sum(StockMovement.quantity)
    ).where(StockMovement.production_plan_id.in_([row.id for row in current]))
        .group_by(StockMovement.production_plan_id, StockMovement.material_id)):
        consumption[plan_id][str(material_id)] = quantity
    plans = tuple(ConfirmedPlan(str(row.id), row.planned_on, str(row.product_id), row.quantity,
                                by_id[row.bom_version_id], consumption[row.id]) for row in current)
    return active, plans, overdue


def purchases_at_cut(db):
    pending = []
    deliveries = defaultdict(list)
    receipts = db.execute(select(PurchaseLine, PurchaseOrder.ordered_on,
        cast(func.timezone(LOCAL_ZONE, PurchaseLine.last_received_at), Date))
        .join(PurchaseOrder, PurchaseLine.order_id == PurchaseOrder.id)
        .where(PurchaseOrder.activated_at.is_not(None)).order_by(PurchaseLine.id))
    for line, ordered, completed in receipts:
        material_id = str(line.material_id)
        quantity = line.ordered_quantity - line.received_quantity - line.cancelled_quantity
        if quantity > ZERO:
            pending.append(PendingReceipt(str(line.id), material_id, quantity, line.expected_on,
                                          line.expected_on is not None))
        if line.received_quantity == line.ordered_quantity and line.cancelled_quantity == ZERO:
            deliveries[material_id].append(CompletedDelivery(str(line.id), ordered, completed, "Recibido"))

    replacement_pending = ReplacementAgreement.quantity - func.coalesce(
        select(func.sum(ReplacementReceipt.quantity)).where(
            ReplacementReceipt.replacement_id == ReplacementAgreement.id).scalar_subquery(), ZERO)
    replacements = db.execute(select(ReplacementAgreement.id, PurchaseLine.material_id, replacement_pending)
        .select_from(ReplacementAgreement)
        .join(SupplierReturn, SupplierReturn.id == ReplacementAgreement.return_id)
        .join(GoodsReceipt, GoodsReceipt.id == SupplierReturn.receipt_id)
        .join(PurchaseLine, PurchaseLine.id == GoodsReceipt.line_id)
        .where(replacement_pending > ZERO).order_by(ReplacementAgreement.id))
    for replacement_id, material_id, quantity in replacements:
        pending.append(PendingReceipt(str(replacement_id), str(material_id), quantity, None, False))
    return tuple(pending), deliveries


@contextmanager
def snapshot_session(db: Session):
    # Una transacción de solo lectura separada evita combinar saldos y pedidos de instantes distintos.
    with db.get_bind().connect().execution_options(isolation_level="REPEATABLE READ") as connection, Session(connection) as read:
        read.execute(text("SET TRANSACTION READ ONLY"))
        yield read


def read_snapshot(db: Session, horizon: int, source: ForecastSource = "operational") -> Snapshot:
    with snapshot_session(db) as read:
        return calculate_snapshot(read, horizon, source)


def calculate_snapshot(read: Session, horizon: int, source: ForecastSource = "operational") -> Snapshot:
    as_of, first = read.execute(select(
        func.transaction_timestamp(), cast(func.timezone(LOCAL_ZONE, func.transaction_timestamp()), Date))).one()
    last = first + timedelta(days=horizon - 1)
    materials = read.execute(select(Material.id, Material.unit, StockBalance.quantity, ReplenishmentSettings)
        .outerjoin(StockBalance, Material.id == StockBalance.material_id)
        .outerjoin(ReplenishmentSettings, Material.id == ReplenishmentSettings.material_id)).all()
    units, stock, settings = {}, {}, {}
    for key, unit, quantity, record in materials:
        code = str(key)
        if quantity is None:
            raise ValueError("Un material carece de saldo físico registrado")
        units[code], stock[code] = unit.value, quantity
        settings[code] = settings_for(record)
    boms, plans, overdue = production_at_cut(read, first, last)
    pending, deliveries = purchases_at_cut(read)
    products, direct, sources = forecasts_at_cut(read, first, last, source, boms, units)
    monthly, errors = history_at_cut(read, first)
    # Los movimientos vinculados a planes ya están atribuidos. Para el pronóstico adicional
    # o directo de hoy, conservar la incertidumbre hasta contar con evidencia de su atención.
    demand = reconcile(first, horizon, active_boms=boms, material_units=units, plans=plans,
                       product_forecasts=products, direct_forecasts=direct, intraday=IntradayActivity())
    projection = project(demand, stock, pending)
    recommendations = []
    for material in projection.materials:
        code = material.material_id
        config = settings[code]
        lead = lead_time(tuple(deliveries[code]), first, manual_days=config.manual_lead_days)
        safety = safety_stock(code, material.unit, first, lead, tuple(monthly[code]), tuple(errors[code]),
                              settings=config)
        recommendations.append(recommend(material, first, lead, safety, config))
    return Snapshot(as_of, first, demand, projection, tuple(recommendations), overdue, sources)
