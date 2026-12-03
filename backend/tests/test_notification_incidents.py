"""Reglas de riesgo crítico y reaviso a partir de la proyección."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.notifications.incidents import Assessment, IncidentDecision, Risk, assess, decide
from app.replenishment.demand import reconcile
from app.replenishment.projection import PendingReceipt, project

TODAY = date(2026, 11, 30)
FRIDAY = TODAY + timedelta(days=4)
MATERIAL = "M6"


def projection(demand, *, stock=10, receipts=()):
    rows = reconcile(TODAY, len(demand), active_boms={}, material_units={MATERIAL: "pza"},
                     direct_forecasts={(TODAY + timedelta(days=i), MATERIAL): Decimal(quantity)
                                       for i, quantity in enumerate(demand) if quantity is not None})
    result, = project(rows, {MATERIAL: Decimal(stock)}, receipts).materials
    return result


def test_zero_stock_without_unmet_demand_does_not_open_an_incident():
    result = projection([10, 0])
    assert result.first_zero == TODAY
    assert assess(result) == Assessment("pza", None, True)
    assert decide(assess(result), None) == IncidentDecision("none")


def test_same_day_receipt_is_available_after_measuring_the_shortage():
    delivery_day = TODAY + timedelta(days=2)
    delivery = PendingReceipt("ext-confirmed", MATERIAL, Decimal(10), delivery_day, True)
    # Los faltantes de 2 y 3 se acumulan hasta la llegada. El siguiente día ya dispone de lo recibido.
    result = projection([10, 2, 3, 12], receipts=(delivery,))
    assessed = assess(result)
    assert assessed.risk == Risk(TODAY + timedelta(days=1), Decimal(5))
    assert result.days[-1].shortage == 2
    assert decide(assessed, None) == IncidentDecision("open", ("new_shortage",))


def test_receipt_in_time_prevents_incident_and_late_unreliable_receipt_is_excluded():
    on_time = PendingReceipt("on-time", MATERIAL, Decimal(10), TODAY, True)
    overdue = PendingReceipt("overdue", MATERIAL, Decimal(20), TODAY - timedelta(days=1), True)
    assert assess(projection([10, 10], receipts=(on_time,))).risk is None
    assert assess(projection([10, 10, 3], receipts=(overdue,))).risk == Risk(
        TODAY + timedelta(days=1), Decimal(13))


@pytest.mark.parametrize("date_shift,quantity,previous,expected,reasons", [
    (0, "100", "100", "keep", ()),
    (0, "110", "100", "keep", ()),
    (0, "124.999", "100", "keep", ()),
    (0, "125", "100", "escalate", ("larger_shortage",)),
    (-1, "90", "100", "escalate", ("earlier_shortage",)),
    (-1, "125", "100", "escalate", ("earlier_shortage", "larger_shortage")),
    (1, "100", "100", "keep", ()),
    (0, "1", "0", "escalate", ("positive_after_zero",)),
])
def test_escalation_compares_against_the_last_notice(date_shift, quantity, previous, expected, reasons):
    last_alerted = Risk(FRIDAY, Decimal(previous))
    risk = Risk(FRIDAY + timedelta(days=date_shift), Decimal(quantity))
    assert decide(Assessment("kg", risk, True), last_alerted) == IncidentDecision(expected, reasons)


def test_relative_increase_also_needs_an_increment_measurable_in_base_unit():
    previous = Risk(FRIDAY, Decimal("0.5"))
    increased = Risk(FRIDAY, Decimal("0.75"))
    assert decide(Assessment("pza", increased, True), previous) == IncidentDecision("keep")
    assert decide(Assessment("kg", increased, True), previous).action == "escalate"


def test_active_incident_closes_with_confirmed_supply_and_later_shortage_can_open_a_new_one():
    original = assess(projection([10, 5]))
    assert original.risk is not None
    after_receipt = assess(projection([10, 5], stock=15))
    assert decide(after_receipt, original.risk) == IncidentDecision("close", ("no_shortage",))
    assert decide(original, None) == IncidentDecision("open", ("new_shortage",))


def test_incomplete_cut_retains_active_incident_but_can_still_detect_known_shortage():
    last_alerted = Risk(FRIDAY, Decimal(15))
    incomplete = assess(projection([10, None]))
    assert not incomplete.complete
    assert decide(incomplete, last_alerted) == IncidentDecision("keep", ("incomplete_projection",))
    shortage = assess(projection([10, None, 5]))
    assert decide(shortage, None) == IncidentDecision("open", ("new_shortage",))
