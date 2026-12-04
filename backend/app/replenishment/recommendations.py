"""Recomendación explicable a partir de una proyección sin nuevas compras."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from typing import Literal

from app.replenishment.demand import ZERO
from app.replenishment.policy import LeadTime, MaterialSettings, SafetyStock, unit_quantum
from app.replenishment.projection import MaterialProjection, ProjectionDay

Priority = Literal["Alta", "Media", "Preventiva"]
Status = Literal["calculable", "no_need", "partial", "not_calculable"]


@dataclass(frozen=True)
class Recommendation:
    material_id: str
    unit: str
    status: Status
    quantity: Decimal | None
    purchase_deadline: date | None
    priority: Priority | None
    arrival_on: date | None
    coverage_starts: date | None
    coverage_ends: date | None
    covered_through: date | None
    uncovered_days: int | None
    opening_at_coverage: Decimal | None
    first_reserve_threat: date | None
    first_shortage: date | None
    critical_risk: bool
    shortage_before_available: Decimal | None
    lead: LeadTime
    safety: SafetyStock
    warnings: tuple[str, ...]


def priority_for(deadline: date, today: date) -> Priority:
    days = (deadline - today).days
    return "Alta" if days <= 0 else "Media" if days <= 7 else "Preventiva"


def coverage_quantity(stock: Decimal, days: tuple[ProjectionDay, ...], reserve: Decimal,
                      unit: str) -> Decimal:
    """Mayor déficit acumulado dentro del tramo, antes de cada llegada diaria."""
    required = ZERO
    remaining_without_order = stock
    for day in days:
        remaining_without_order -= day.known_demand
        required = max(required, reserve - remaining_without_order)
        # La falta acumulada es teórica para dimensionar el pedido único inicial.
        remaining_without_order += sum((record.quantity for record in day.expected_receipts), ZERO)
    return required.quantize(unit_quantum(unit), rounding=ROUND_CEILING)


def recommend(projection: MaterialProjection, today: date, lead: LeadTime, safety: SafetyStock,
              settings: MaterialSettings) -> Recommendation:
    days = projection.days
    if not days or (days[0].day - today).days not in (0, 1):
        raise ValueError("La proyección debe comenzar hoy o mañana")
    reserve = safety.quantity
    reserve_threat = next((day.day for day in days if reserve is not None and day.before_receipts < reserve), None)
    critical = projection.first_shortage is not None
    need = min((day for day in (reserve_threat, projection.first_shortage) if day is not None), default=None)
    purchase = need - timedelta(days=lead.days + 1) if need is not None and lead.days is not None else None
    priority = priority_for(purchase, today) if purchase is not None else None
    arrival = (max(today, purchase) if purchase is not None else today) + timedelta(days=lead.days) if lead.days is not None else None
    warnings = list(safety.warnings)
    coverage = settings.coverage_days
    if lead.days is None and "unknown_lead_time" not in warnings:
        warnings.append("unknown_lead_time")
    if reserve is None:
        warnings.append("unknown_safety_stock")
    if coverage is None:
        warnings.append("coverage_not_configured")
    incomplete_demand = any(not day.complete for day in days)
    if incomplete_demand:
        warnings.append("incomplete_demand")
    late_shortage = None if arrival is None else sum((day.shortage for day in days if day.day <= arrival), ZERO)
    if late_shortage:
        warnings.append("shortage_before_purchase_available")

    start = end = through = None
    uncovered = None
    stock = quantity = None
    status: Status = "not_calculable"
    if arrival is not None and coverage is not None:
        if coverage > 0:
            start, end = arrival + timedelta(days=1), arrival + timedelta(days=coverage)
            covered = tuple(day for day in days if start <= day.day <= end)
            through = covered[-1].day if covered else None
            uncovered = coverage - len(covered)
            if uncovered:
                warnings.append("coverage_outside_horizon")
            arrival_row = next((day for day in days if day.day == arrival), None)
            if arrival_row is not None:
                stock = arrival_row.closing
            elif arrival == days[0].day - timedelta(days=1):
                stock = days[0].opening
            if reserve is not None:
                if stock is not None and covered:
                    quantity = coverage_quantity(stock, covered, reserve, projection.unit)
                if (uncovered or any(not day.complete for day in covered)
                        or (arrival_row and not arrival_row.complete) or (need is None and incomplete_demand)):
                    status = "partial"
                else:
                    status = "no_need" if quantity == ZERO and need is None else "calculable"
        elif reserve is not None:
            # Cobertura cero explícita. El análisis de riesgos se conserva.
            uncovered, quantity = 0, ZERO
            status = "partial" if incomplete_demand else "no_need" if need is None else "calculable"
    if status == "no_need":
        arrival = start = end = through = stock = None
    return Recommendation(projection.material_id, projection.unit, status, quantity, purchase, priority,
                          arrival, start, end, through,
                          uncovered, stock, reserve_threat, projection.first_shortage, critical,
                          late_shortage, lead, safety, tuple(warnings))
