"""Simula inventario diario desde un corte y sus recepciones pendientes."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from app.ai.baselines import MAX_HORIZON
from app.replenishment.demand import ZERO, DemandDay, check_quantity


@dataclass(frozen=True)
class PendingReceipt:
    reference: str
    material_id: str
    quantity: Decimal
    expected_on: date | None
    reliable: bool


@dataclass(frozen=True)
class ExcludedReceipt:
    receipt: PendingReceipt
    reason: Literal["past_due", "unreliable", "outside_horizon"]


@dataclass(frozen=True)
class ProjectionDay:
    day: date
    opening: Decimal
    known_demand: Decimal
    fulfilled: Decimal
    shortage: Decimal
    before_receipts: Decimal
    expected_receipts: tuple[PendingReceipt, ...]
    closing: Decimal
    complete: bool


@dataclass(frozen=True)
class MaterialProjection:
    material_id: str
    unit: str
    days: tuple[ProjectionDay, ...]
    first_zero: date | None
    first_shortage: date | None


@dataclass(frozen=True)
class Projection:
    materials: tuple[MaterialProjection, ...]
    excluded_receipts: tuple[ExcludedReceipt, ...]


def project(demand: tuple[DemandDay, ...], opening_stock: Mapping[str, Decimal],
            pending_receipts: tuple[PendingReceipt, ...] = ()) -> Projection:
    if not 1 <= len(demand) <= MAX_HORIZON:
        raise ValueError("La proyección debe cubrir entre 1 y 90 días")
    start, end = demand[0].day, demand[-1].day
    units = {row.material_id: row.unit for row in demand[0].materials}
    if units.keys() != opening_stock.keys():
        raise ValueError("Las existencias del corte deben cubrir todos los materiales")
    stock = dict(opening_stock)
    for quantity in stock.values():
        check_quantity(quantity)

    receipts_by_day = defaultdict(list)
    excluded = []
    references = set()
    for receipt in pending_receipts:
        if not receipt.reference or receipt.reference in references or receipt.material_id not in units:
            raise ValueError("Recepción repetida o material fuera de catálogo")
        references.add(receipt.reference)
        check_quantity(receipt.quantity, strictly_positive=True)
        if receipt.expected_on is not None and receipt.expected_on < start:
            excluded.append(ExcludedReceipt(receipt, "past_due"))
        elif not receipt.reliable or receipt.expected_on is None:
            excluded.append(ExcludedReceipt(receipt, "unreliable"))
        elif receipt.expected_on > end:
            excluded.append(ExcludedReceipt(receipt, "outside_horizon"))
        else:
            receipts_by_day[receipt.expected_on, receipt.material_id].append(receipt)

    output = defaultdict(list)
    complete = dict.fromkeys(units, True)
    for offset, day in enumerate(demand):
        current_units = {row.material_id: row.unit for row in day.materials}
        if (day.day != start + timedelta(days=offset) or current_units != units
                or len(day.materials) != len(units)):
            raise ValueError("La demanda debe ser diaria, continua y sin materiales repetidos")
        for row in day.materials:
            code, required = row.material_id, row.known_quantity
            check_quantity(required)
            opening = stock[code]
            fulfilled = min(opening, required)
            before_receipts = opening - fulfilled
            receipts = tuple(receipts_by_day[day.day, code])
            closing = before_receipts + sum((receipt.quantity for receipt in receipts), ZERO)
            stock[code] = closing
            # Un día desconocido puede afectar a los saldos de todos los días posteriores.
            complete[code] = complete[code] and row.complete
            output[code].append(ProjectionDay(day.day, opening, required, fulfilled, required - fulfilled,
                                              before_receipts, receipts, closing, complete[code]))

    materials = tuple(MaterialProjection(
        code, unit, tuple(output[code]),
        next((day.day for day in output[code] if day.before_receipts == ZERO), None),
        next((day.day for day in output[code] if day.shortage > ZERO), None),
    ) for code, unit in sorted(units.items()))
    return Projection(materials, tuple(excluded))
