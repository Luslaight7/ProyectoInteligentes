"""Decide cuándo una proyección justifica una alerta crítica."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from app.replenishment.policy import unit_quantum
from app.replenishment.projection import MaterialProjection

INCREASE_FACTOR = Decimal("1.25")
Action = Literal["none", "open", "keep", "escalate", "close"]
Reason = Literal["new_shortage", "earlier_shortage", "larger_shortage", "positive_after_zero",
                 "no_shortage", "incomplete_projection"]


@dataclass(frozen=True)
class Risk:
    first_shortage: date
    shortage_quantity: Decimal


@dataclass(frozen=True)
class Assessment:
    unit: str
    risk: Risk | None
    complete: bool


@dataclass(frozen=True)
class IncidentDecision:
    action: Action
    reasons: tuple[Reason, ...] = ()


def assess(projection: MaterialProjection) -> Assessment:
    """Acumula el faltante hasta la primera llegada utilizable tras detectarlo."""
    complete = all(day.complete for day in projection.days)
    if projection.first_shortage is None:
        return Assessment(projection.unit, None, complete)

    quantity = Decimal(0)
    for day in projection.days:
        if day.day < projection.first_shortage:
            continue
        # La llegada prevista se incorpora después de atender la demanda de ese día.
        quantity += day.shortage
        if day.expected_receipts:
            break
    return Assessment(projection.unit, Risk(projection.first_shortage, quantity), complete)


def decide(assessment: Assessment, last_alerted: Risk | None) -> IncidentDecision:
    """Compara el corte actual con la última alerta emitida del incidente activo."""
    risk = assessment.risk
    if risk is None:
        if last_alerted is None:
            return IncidentDecision("none")
        if assessment.complete:
            return IncidentDecision("close", ("no_shortage",))
        return IncidentDecision("keep", ("incomplete_projection",))
    if last_alerted is None:
        return IncidentDecision("open", ("new_shortage",))

    reasons: list[Reason] = []
    if risk.first_shortage < last_alerted.first_shortage:
        reasons.append("earlier_shortage")
    previous = last_alerted.shortage_quantity
    if previous == 0 and risk.shortage_quantity > 0:
        reasons.append("positive_after_zero")
    elif (previous > 0 and risk.shortage_quantity >= previous * INCREASE_FACTOR
          and risk.shortage_quantity - previous >= unit_quantum(assessment.unit)):
        reasons.append("larger_shortage")
    return IncidentDecision("escalate", tuple(reasons)) if reasons else IncidentDecision("keep")
