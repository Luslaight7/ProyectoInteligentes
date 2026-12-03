"""Origen y cantidad de la demanda de materiales por día local."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from app.ai.baselines import MAX_HORIZON

ZERO = Decimal(0)
DailyForecasts = Mapping[tuple[date, str], Decimal | None]
Origin = Literal["plan", "additional_product", "direct"]


@dataclass(frozen=True)
class Bom:
    version_id: str
    product_id: str
    quantities: Mapping[str, Decimal]


@dataclass(frozen=True)
class ConfirmedPlan:
    plan_id: str
    day: date
    product_id: str
    units: int
    bom: Bom
    consumed: Mapping[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True)
class Fulfillment:
    quantity: Decimal
    complete: bool


@dataclass(frozen=True)
class IntradayActivity:
    additional_products: Mapping[str, Fulfillment] = field(default_factory=dict)
    direct_materials: Mapping[str, Fulfillment] = field(default_factory=dict)


@dataclass(frozen=True)
class ProductDay:
    product_id: str
    forecast_units: Decimal | None
    confirmed_units: int
    total_units: Decimal | None
    additional_units: Decimal | None
    additional_bom_id: str | None
    additional_status: Literal["calculable", "unknown_forecast", "missing_bom"]
    additional_pending_units: Decimal | None
    intraday_uncertain: bool


@dataclass(frozen=True)
class Contribution:
    origin: Origin
    quantity: Decimal
    product_id: str | None = None
    plan_id: str | None = None
    bom_version_id: str | None = None


@dataclass(frozen=True)
class MaterialDay:
    material_id: str
    unit: str
    known_quantity: Decimal
    confirmed_pending: Decimal
    additional_estimated: Decimal
    direct_forecast: Decimal | None
    direct_pending: Decimal | None
    unknown_products: tuple[str, ...]
    contributions: tuple[Contribution, ...]
    intraday_uncertain_sources: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return self.direct_forecast is not None and not self.unknown_products and not self.intraday_uncertain_sources


@dataclass(frozen=True)
class DemandDay:
    day: date
    products: tuple[ProductDay, ...]
    materials: tuple[MaterialDay, ...]
    unallocated_products: tuple[str, ...]

    @property
    def complete(self) -> bool:
        return not self.unallocated_products and all(row.complete for row in self.materials)


def check_quantity(value, *, strictly_positive=False):
    if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO or (strictly_positive and value == ZERO):
        raise ValueError("La demanda debe usar cantidades decimales finitas y no negativas")


def check_bom(bom: Bom, product_id: str, units: Mapping[str, str]):
    if not bom.version_id or bom.product_id != product_id or not bom.quantities:
        raise ValueError("BOM vacía o incompatible con el producto")
    for material, quantity in bom.quantities.items():
        if material not in units:
            raise ValueError(f"Material de BOM fuera del catálogo: {material}")
        check_quantity(quantity, strictly_positive=True)
        if units[material] == "pza" and quantity != quantity.to_integral_value():
            raise ValueError("Una partida de BOM en piezas debe ser entera")
        if units[material] != "pza" and quantity.as_tuple().exponent < -3:
            raise ValueError("Una partida de BOM en kg o m admite hasta tres decimales")


def remaining_estimate(estimate, after_cut, evidence):
    if estimate is None or not after_cut or estimate == ZERO:
        return estimate, False
    if evidence is None:
        return estimate, True
    pending = max(ZERO, estimate - evidence.quantity)
    return pending, pending > ZERO and not evidence.complete


def reconcile(
    start_on: date, horizon: int, *, active_boms: Mapping[str, Bom | None],
    material_units: Mapping[str, str], plans: tuple[ConfirmedPlan, ...] = (),
    product_forecasts: DailyForecasts | None = None, direct_forecasts: DailyForecasts | None = None,
    intraday: IntradayActivity | None = None,
) -> tuple[DemandDay, ...]:
    """Concilia fechas entregadas por el adaptador, sin mover existencias."""
    if type(horizon) is not int or not 1 <= horizon <= MAX_HORIZON:
        raise ValueError("El horizonte debe estar entre 1 y 90 días")
    if any(unit not in ("pza", "kg", "m") for unit in material_units.values()):
        raise ValueError("Unidad de material no reconocida")
    days = tuple(start_on + timedelta(days=i) for i in range(horizon))
    day_set = set(days)
    product_forecasts = {} if product_forecasts is None else product_forecasts
    direct_forecasts = {} if direct_forecasts is None else direct_forecasts
    for forecasts, scope in ((product_forecasts, active_boms), (direct_forecasts, material_units)):
        for (day, item_id), value in forecasts.items():
            if day not in day_set or item_id not in scope:
                raise ValueError("Pronóstico fuera del horizonte o del catálogo")
            if value is not None:
                check_quantity(value)
    if intraday is not None:
        for evidence, scope in ((intraday.additional_products, active_boms), (intraday.direct_materials, material_units)):
            for item_id, activity in evidence.items():
                if item_id not in scope or type(activity.complete) is not bool:
                    raise ValueError("Evidencia intradiaria fuera de alcance")
                check_quantity(activity.quantity)
    versions = {}

    def register_bom(bom, product_id):
        check_bom(bom, product_id, material_units)
        if versions.setdefault(bom.version_id, bom) != bom:
            raise ValueError("Una versión de BOM debe conservar una sola composición")

    for product_id, bom in active_boms.items():
        if bom is not None:
            register_bom(bom, product_id)
    plan_ids = set()
    grouped = defaultdict(list)
    for plan in plans:
        if (not plan.plan_id or plan.plan_id in plan_ids or plan.day not in day_set
                or plan.product_id not in active_boms or type(plan.units) is not int or plan.units < 1):
            raise ValueError("Plan repetido, fuera de alcance o con cantidad inválida")
        register_bom(plan.bom, plan.product_id)
        for material, value in plan.consumed.items():
            if material not in material_units:
                raise ValueError("Consumo histórico de un material desconocido")
            check_quantity(value)
        grouped[plan.day, plan.product_id].append(plan)
        plan_ids.add(plan.plan_id)

    results = []
    for day in days:
        sources = defaultdict(list)
        unknown = defaultdict(list)
        uncertain = defaultdict(list)
        unallocated = []
        product_rows = []
        activity = intraday if day == start_on else None
        for product_id, bom in sorted(active_boms.items()):
            day_plans = sorted(grouped[day, product_id], key=lambda plan: plan.plan_id)
            confirmed = sum(plan.units for plan in day_plans)
            for plan in day_plans:
                for material, unit_quantity in sorted(plan.bom.quantities.items()):
                    pending = max(ZERO, plan.units * unit_quantity - plan.consumed.get(material, ZERO))
                    if pending > ZERO:
                        sources[material].append(Contribution("plan", pending, product_id, plan.plan_id, plan.bom.version_id))

            forecast = product_forecasts.get((day, product_id))
            total = max(Decimal(confirmed), forecast) if forecast is not None else None
            additional = total - confirmed if total is not None else None
            remaining, incomplete = remaining_estimate(
                additional, activity is not None, activity.additional_products.get(product_id) if activity else None)
            bom_id = None
            status = "calculable"
            if additional is None:
                status = "unknown_forecast"
                if bom is None:
                    unallocated.append(product_id)
                else:
                    for material in bom.quantities:
                        unknown[material].append(product_id)
            elif remaining > ZERO:
                if bom is None:
                    status = "missing_bom"
                    unallocated.append(product_id)
                else:
                    bom_id = bom.version_id
                    for material, unit_quantity in sorted(bom.quantities.items()):
                        if incomplete:
                            uncertain[material].append(f"product/{product_id}")
                        sources[material].append(Contribution("additional_product", remaining * unit_quantity,
                                                              product_id, bom_version_id=bom_id))
            product_rows.append(ProductDay(product_id, forecast, confirmed, total, additional, bom_id, status,
                                          remaining, incomplete))

        material_rows = []
        for material, unit in sorted(material_units.items()):
            direct_forecast = direct_forecasts.get((day, material))
            direct, incomplete = remaining_estimate(
                direct_forecast, activity is not None,
                activity.direct_materials.get(material) if activity else None)
            if incomplete:
                uncertain[material].append(f"direct/{material}")
            if direct is not None and direct > ZERO:
                sources[material].append(Contribution("direct", direct))
            contributions = tuple(sources[material])
            confirmed_pending = sum((item.quantity for item in contributions if item.origin == "plan"), ZERO)
            additional_estimated = sum((item.quantity for item in contributions if item.origin == "additional_product"), ZERO)
            known = confirmed_pending + additional_estimated + (direct if direct is not None else ZERO)
            # Una receta que falta impide saber qué insumos requeriría ese producto.
            unknown_products = tuple(sorted(set(unknown[material]) | set(unallocated)))
            material_rows.append(MaterialDay(material, unit, known, confirmed_pending, additional_estimated,
                                             direct_forecast, direct, unknown_products, contributions,
                                             tuple(uncertain[material])))
        results.append(DemandDay(day, tuple(product_rows), tuple(material_rows), tuple(unallocated)))
    return tuple(results)
