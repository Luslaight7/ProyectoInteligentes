"""Plazo de entrega y stock de seguridad calculados por material."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_CEILING
from typing import Literal

from app.replenishment.demand import ZERO, check_quantity

DEFAULT_Z = Decimal("1.28")
CV_LIMIT = Decimal("0.20")
MIN_COMPLETE_DELIVERIES = 5
REQUIRED_MONTHS = 12


@dataclass(frozen=True)
class CompletedDelivery:
    line_id: str
    ordered_on: date
    completed_on: date | None
    status: str


@dataclass(frozen=True)
class LeadTime:
    days: int | None
    source: Literal["p80", "manual", "unknown"]
    sample_count: int
    p80_days: Decimal | None = None
    provisional: bool = False


@dataclass(frozen=True)
class MonthlyUsage:
    month: date
    quantity: Decimal | None
    complete: bool = True


@dataclass(frozen=True)
class MaterialError:
    material_id: str
    unit: str
    target_on: date
    issued_on: date
    trained_through: date
    projected_material_total: Decimal
    actual_material_total: Decimal | None


@dataclass(frozen=True)
class SafetyStock:
    eligible: bool
    eligibility_reason: str
    monthly_cv: Decimal | None
    quantity: Decimal | None
    minimum: Decimal | None
    dynamic: Decimal | None
    error_sigma: Decimal | None
    error_samples: int
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class MaterialSettings:
    coverage_days: int | None = None
    manual_lead_days: int | None = None
    minimum_stock: Decimal | None = None
    z: Decimal = DEFAULT_Z

    def __post_init__(self):
        if self.coverage_days is not None:
            check_days(self.coverage_days, "Cobertura")
        if self.manual_lead_days is not None:
            check_days(self.manual_lead_days, "Plazo manual")
        if self.minimum_stock is not None:
            check_quantity(self.minimum_stock)
        check_quantity(self.z, strictly_positive=True)


def check_days(value: int, label: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label} debe expresarse en días naturales enteros no negativos")


def lead_time(records: tuple[CompletedDelivery, ...], cutoff: date, *,
              manual_days: int | None = None) -> LeadTime:
    if manual_days is not None:
        check_days(manual_days, "Plazo manual")
    samples, seen = [], set()
    for record in records:
        if not record.line_id or record.line_id in seen:
            raise ValueError("Partida sin identificador o repetida")
        seen.add(record.line_id)
        if record.status != "Recibido" or record.completed_on is None or record.completed_on > cutoff:
            continue
        if record.completed_on < record.ordered_on:
            raise ValueError("La recepción completa no puede ser anterior al pedido")
        samples.append((record.completed_on - record.ordered_on).days)
    if len(samples) < MIN_COMPLETE_DELIVERIES:
        return LeadTime(manual_days, "manual" if manual_days is not None else "unknown", len(samples))
    samples.sort()
    index = Decimal("0.8") * (len(samples) - 1)
    left = int(index)
    # El percentil interpola entre dos muestras contiguas de la lista ordenada.
    percentile = samples[left] + (index - left) * (samples[left + 1] - samples[left])
    return LeadTime(int(percentile.to_integral_value(rounding=ROUND_CEILING)), "p80", len(samples),
                    percentile, provisional=len(samples) < 10)


def variance(values: list[Decimal], mean: Decimal) -> Decimal:
    return sum(((value - mean) ** 2 for value in values), ZERO) / len(values)


def last_complete_months(cutoff: date) -> tuple[date, ...]:
    current = cutoff.year * 12 + cutoff.month - 1
    return tuple(date(month // 12, month % 12 + 1, 1)
                 for month in range(current - REQUIRED_MONTHS, current))


def monthly_eligibility(monthly, cutoff):
    records = {}
    for row in monthly:
        if row.month.day != 1 or row.month in records:
            raise ValueError("El consumo mensual requiere meses únicos identificados por su primer día")
        if row.quantity is not None:
            check_quantity(row.quantity)
        records[row.month] = row
    recent = [records.get(month) for month in last_complete_months(cutoff)]
    if any(row is None or not row.complete or row.quantity is None for row in recent):
        return False, "incomplete_months", None
    quantities = [row.quantity for row in recent]
    mean = sum(quantities, ZERO) / REQUIRED_MONTHS
    if mean == ZERO:
        return False, "zero_mean", None
    monthly_variance = variance(quantities, mean)
    cv = monthly_variance.sqrt() / mean
    # Comparar cuadrados conserva el límite inclusivo incluso en el valor exacto de 20 %.
    eligible = monthly_variance <= (CV_LIMIT * mean) ** 2
    return eligible, "eligible" if eligible else "excess_variation", cv


def calculate_sigma(errors, material_id, unit, cutoff):
    by_day = {}
    for row in errors:
        if (row.material_id != material_id or row.unit != unit or row.actual_material_total is None
                or not row.trained_through < row.issued_on <= row.target_on < cutoff):
            continue
        check_quantity(row.projected_material_total)
        check_quantity(row.actual_material_total)
        # Una sola observación por día. Preferir la emisión válida más cercana al día evaluado.
        difference = row.projected_material_total - row.actual_material_total
        previous = by_day.get(row.target_on)
        if previous is None or row.issued_on > previous[0]:
            by_day[row.target_on] = row.issued_on, difference
        elif row.issued_on == previous[0] and difference != previous[1]:
            raise ValueError("Más de un error vigente para la misma serie, fecha y emisión")
    values = [difference for _, difference in by_day.values()]
    if len(values) < 2:
        return None, len(values)
    mean = sum(values, ZERO) / len(values)
    return variance(values, mean).sqrt(), len(values)


def unit_quantum(unit: str) -> Decimal:
    if unit not in ("pza", "kg", "m"):
        raise ValueError("Unidad de material no reconocida")
    return Decimal(1) if unit == "pza" else Decimal("0.001")


def safety_stock(material_id: str, unit: str, cutoff: date, lead: LeadTime,
                 monthly: tuple[MonthlyUsage, ...], errors: tuple[MaterialError, ...] = (), *,
                 settings: MaterialSettings = MaterialSettings()) -> SafetyStock:
    precision = unit_quantum(unit)
    eligible, reason, cv = monthly_eligibility(monthly, cutoff)
    if not eligible:
        return SafetyStock(False, reason, cv, ZERO, settings.minimum_stock, None, None, 0, ())
    sigma, count = calculate_sigma(errors, material_id, unit, cutoff)
    warnings = []
    if sigma is None:
        warnings.append("insufficient_forecast_errors")
    if lead.days is None:
        warnings.append("unknown_lead_time")
    if settings.minimum_stock is None:
        warnings.append("minimum_not_configured")
    dynamic = None
    if lead.days is not None and sigma is not None:
        check_days(lead.days, "Plazo de entrega")
        dynamic = settings.z * sigma * Decimal(lead.days).sqrt()
    candidates = [value for value in (settings.minimum_stock, dynamic) if value is not None]
    quantity = max(candidates).quantize(precision, rounding=ROUND_CEILING) if candidates else None
    if quantity is None:
        warnings.append("incomplete_configuration")
    return SafetyStock(True, reason, cv, quantity, settings.minimum_stock, dynamic, sigma, count, tuple(warnings))
