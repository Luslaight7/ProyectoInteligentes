"""Fechas, prioridades y tamaño mínimo de compras recomendadas."""

from datetime import date, timedelta
from decimal import Decimal as D
import unittest

from app.replenishment.demand import reconcile
from app.replenishment.policy import LeadTime, MaterialSettings, SafetyStock
from app.replenishment.projection import PendingReceipt, project
from app.replenishment.recommendations import priority_for, recommend

TODAY = date(2026, 11, 30)
CODE = "M27"


def on(offset):
    return TODAY + timedelta(days=offset)


def receipt(offset, amount, reference="order-1"):
    return PendingReceipt(reference, CODE, D(amount), on(offset), True)


def run(forecasts, *, stock=0, coverage=3, lead=0, reserve=0, receipts=(), unit="pza", starts=0):
    demand = reconcile(on(starts), len(forecasts), active_boms={}, material_units={CODE: unit},
                       direct_forecasts={(on(starts + i), CODE): None if value is None else D(value)
                                         for i, value in enumerate(forecasts)})
    projection, = project(demand, {CODE: D(stock)}, receipts).materials
    lead_time = LeadTime(lead, "manual" if lead is not None else "unknown", 0)
    quantity = D(reserve) if reserve is not None else None
    safety = SafetyStock(True, "eligible", D(0), quantity, quantity, None, None, 0, ())
    return recommend(projection, TODAY, lead_time, safety, MaterialSettings(coverage_days=coverage))


class RecommendationTests(unittest.TestCase):
    def test_lead_and_end_of_day_convention_set_deadline(self):
        result = run((0, 0, 0, 10, 10, 10), lead=2)
        self.assertEqual((result.purchase_deadline, result.arrival_on, result.priority), (TODAY, on(2), "Alta"))
        self.assertEqual((result.coverage_starts, result.coverage_ends, result.quantity), (on(3), on(5), 30))
        self.assertEqual(result.shortage_before_available, 0)

    def test_inventory_covers_need_and_reserve_without_purchase(self):
        result = run((1,) * 90, stock=100, reserve=10, lead=4)
        self.assertEqual((result.status, result.quantity), ("no_need", 0))
        self.assertIsNone(result.purchase_deadline)
        self.assertIsNone(result.arrival_on)
        self.assertFalse(result.critical_risk)

    def test_late_purchase_cannot_satisfy_demand_before_or_on_receipt_day(self):
        result = run((10, 10, 10, 10, 10, 10), stock=3, lead=2)
        self.assertEqual(result.purchase_deadline, on(-3))
        self.assertEqual(result.arrival_on, on(2))
        self.assertEqual(result.shortage_before_available, 27)
        self.assertEqual(result.quantity, 30)
        self.assertIn("shortage_before_purchase_available", result.warnings)

    def test_minimal_quantity_protects_reserve_and_respects_intermediate_delivery(self):
        result = run((0, 10, 10, 10), stock=5, reserve=5, receipts=(receipt(2, 30),))
        self.assertEqual((result.coverage_starts, result.coverage_ends), (on(1), on(3)))
        self.assertEqual(result.opening_at_coverage, 5)
        self.assertEqual(result.quantity, 20)
        early = run((0, 10, 10, 10), stock=5, reserve=5, receipts=(receipt(1, 30),))
        self.assertEqual(early.quantity, 10)

    def test_coverage_from_the_day_after_arrival_and_rounding(self):
        result = run((1, "0.1", "0.2", "0.3"), unit="kg")
        self.assertEqual(result.arrival_on, TODAY)
        self.assertEqual((result.coverage_starts, result.coverage_ends), (on(1), on(3)))
        self.assertEqual((result.shortage_before_available, result.quantity), (1, D("0.600")))
        pieces = run((1, "0.1", "0.2", "0.3"))
        self.assertEqual(pieces.quantity, 1)

    def test_horizon_reports_uncovered_days_without_projecting_beyond_limit(self):
        result = run((1,) * 90, coverage=65, lead=40, starts=1)
        self.assertEqual(result.status, "partial")
        self.assertEqual((result.coverage_ends, result.covered_through, result.uncovered_days), (on(105), on(90), 15))
        self.assertEqual(result.quantity, 50)
        outside = run((1,) * 90, coverage=5, lead=100, starts=1)
        self.assertEqual(outside.status, "partial")
        self.assertIsNone(outside.quantity)
        self.assertEqual(outside.uncovered_days, 5)

    def test_missing_policy_has_explicit_warning_and_preserves_risk(self):
        for settings, warning in (({"coverage": None}, "coverage_not_configured"),
                                  ({"lead": None}, "unknown_lead_time"), ({"reserve": None}, "unknown_safety_stock")):
            with self.subTest(settings=settings):
                result = run((1, 2, 3, 4), **settings)
                self.assertEqual(result.status, "not_calculable")
                self.assertIsNone(result.quantity)
                self.assertTrue(result.critical_risk)
                self.assertIn(warning, result.warnings)
                if "lead" in settings:
                    self.assertIsNone(result.purchase_deadline)
                    self.assertIsNone(result.priority)

    def test_priority_is_independent_of_stockout_signal_and_keeps_boundaries(self):
        for offset, label in ((-1, "Alta"), (0, "Alta"), (1, "Media"), (7, "Media"), (8, "Preventiva")):
            self.assertEqual(priority_for(on(offset), TODAY), label)
        reserve_only = run((0, 5, 0, 0), stock=8, reserve=4)
        self.assertEqual(reserve_only.first_reserve_threat, on(1))
        self.assertFalse(reserve_only.critical_risk)
        critical = run((0,) * 8 + (20, 1, 1), coverage=2)
        self.assertTrue(critical.critical_risk)
        self.assertEqual(critical.priority, "Media")

    def test_unknown_demand_is_never_reported_as_full_coverage(self):
        result = run((0, None, 4, 0), stock=100)
        self.assertEqual(result.status, "partial")
        self.assertIn("incomplete_demand", result.warnings)
        self.assertIsNone(result.first_shortage)
