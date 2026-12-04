"""Construye observaciones históricas y particiones temporales para el modelo."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from simulations.catalog import Catalog
from simulations.operations import OperationsHistory


@dataclass(frozen=True)
class Observation:
    day: date
    series_code: str
    unit: str
    observed_quantity: Decimal | int | None
    quality: Literal["observed", "missing", "censored"]
    available_on: date


@dataclass(frozen=True)
class Period:
    start_on: date
    end_on: date


def temporal_periods(catalog: Catalog) -> dict[str, Period]:
    def month_at(offset):
        year, month = divmod(catalog.start_on.month - 1 + offset, 12)
        return date(catalog.start_on.year + year, month + 1, 1)

    return {
        "train": Period(month_at(0), month_at(16) - timedelta(days=1)),
        "validation": Period(month_at(16), month_at(21) - timedelta(days=1)),
        "test": Period(month_at(21), catalog.end_on),
    }


def make_observation(day, code, unit, requested, fulfilled, shortage, *, missing):
    available_on = day + timedelta(days=1)
    if missing:
        return Observation(day, code, unit, None, "missing", available_on)
    if shortage:
        return Observation(day, code, unit, fulfilled, "censored", available_on)
    return Observation(day, code, unit, requested, "observed", available_on)


def build_observations(catalog: Catalog, history: OperationsHistory):
    """Inyecta ausencias de registro sin borrar la verdad separada del simulador."""
    product_missing_on = catalog.start_on + timedelta(days=200)
    direct_missing_on = catalog.start_on + timedelta(days=120)
    products = tuple(make_observation(
        row.day, row.product_code, "pza", row.requested_quantity, row.fulfilled_quantity,
        row.missing_from_stock, missing=row.product_code == "P02" and row.day == product_missing_on,
    ) for row in history.product_service)
    direct = tuple(make_observation(
        row.day, row.material_code, row.unit, row.direct_requested, row.direct_fulfilled,
        row.direct_missing, missing=row.material_code == "M27" and row.day == direct_missing_on,
    ) for row in history.material_days)
    return products, direct


def observed_as_of(rows, cutoff: date):
    """Devuelve observaciones ya disponibles, sin convertir faltantes en ceros."""
    return tuple(row for row in rows if row.available_on <= cutoff)
