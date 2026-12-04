"""Saldos y faltantes proyectados con corte intradiario."""

from datetime import date, timedelta
from decimal import Decimal as D
import unittest

from app.replenishment.demand import Bom, ConfirmedPlan, Fulfillment, IntradayActivity, reconcile
from app.replenishment.projection import PendingReceipt, project

START = date(2026, 11, 27)
TOMORROW = START + timedelta(days=1)
THIRD = START + timedelta(days=2)


def demands(*values):
    return reconcile(START, len(values), active_boms={}, material_units={"M27": "pza"},
                     direct_forecasts={(START + timedelta(days=i), "M27"): value
                                       for i, value in enumerate(values)})


class ProjectionTests(unittest.TestCase):
    def test_expected_receipts_only_help_from_next_day(self):
        demand = demands(D(10), D(10), D(10), D(10))
        receipt = PendingReceipt("line-a", "M27", D(30), THIRD, True)
        material, = project(demand, {"M27": D(25)}, (receipt,)).materials
        self.assertEqual([day.closing for day in material.days], [15, 5, 30, 20])
        self.assertEqual([day.shortage for day in material.days], [0, 0, 5, 0])
        self.assertEqual(material.days[2].expected_receipts, (receipt,))
        self.assertEqual(material.first_shortage, THIRD)

    def test_exact_zero_is_separate_from_positive_shortage(self):
        material, = project(demands(D(10), D(0), D(1)), {"M27": D(10)}).materials
        self.assertEqual(material.first_zero, START)
        self.assertEqual(material.first_shortage, THIRD)
        self.assertEqual(material.days[1].shortage, 0)

    def test_expired_unreliable_and_outside_receipts_are_explained(self):
        receipts = (
            PendingReceipt("old", "M27", D(30), START - timedelta(days=1), True),
            PendingReceipt("unconfirmed", "M27", D(30), TOMORROW, False),
            PendingReceipt("undated", "M27", D(30), None, True),
            PendingReceipt("after", "M27", D(30), THIRD, True),
            PendingReceipt("rescheduled", "M27", D(5), TOMORROW, True),
        )
        result = project(demands(D(1), D(3)), {"M27": D(3)}, receipts)
        self.assertEqual({item.receipt.reference: item.reason for item in result.excluded_receipts},
                         {"old": "past_due", "unconfirmed": "unreliable", "undated": "unreliable",
                          "after": "outside_horizon"})
        self.assertEqual(result.materials[0].days[1].shortage, 1)
        self.assertEqual(result.materials[0].days[1].closing, 5)

    def test_physical_receipt_is_part_of_opening_stock_only_pending_is_projected(self):
        pending = (PendingReceipt("remaining", "M27", D(3), START, True),)
        material, = project(demands(D(10)), {"M27": D(7)}, pending).materials
        day, = material.days
        self.assertEqual((day.opening, day.fulfilled, day.shortage, day.closing), (7, 7, 3, 3))

    def test_unknown_demand_keeps_future_stock_incomplete(self):
        material, = project(demands(D(1), None, D(5)), {"M27": D(10)}).materials
        self.assertEqual([row.complete for row in material.days], [True, False, False])
        self.assertIsNone(material.first_shortage)

    def test_intraday_subtraction_is_by_origin_and_only_applies_to_today(self):
        bom = Bom("v1", "P01", {"M27": D(2)})
        plan = ConfirmedPlan("A", START, "P01", 10, bom, {"M27": D(8)})
        days = reconcile(START, 2, active_boms={"P01": bom}, material_units={"M27": "pza"}, plans=(plan,),
                         product_forecasts={(START, "P01"): D(15), (TOMORROW, "P01"): D(5)},
                         direct_forecasts={(START, "M27"): D(9), (TOMORROW, "M27"): D(9)},
                         intraday=IntradayActivity({"P01": Fulfillment(D(2), True)},
                                                   {"M27": Fulfillment(D(5), True)}))
        today, tomorrow = (day.materials[0] for day in days)
        self.assertEqual((today.confirmed_pending, today.additional_estimated, today.direct_pending), (12, 6, 4))
        self.assertEqual((today.known_quantity, tomorrow.known_quantity), (22, 19))
        self.assertEqual(days[0].products[0].additional_pending_units, 3)
        self.assertEqual(today.direct_forecast, 9)
        self.assertTrue(today.complete)
        result = project(days, {"M27": D(22)})
        self.assertEqual(result.materials[0].first_shortage, TOMORROW)

    def test_partial_attribution_stays_marked_and_overconsumption_does_not_create_stock(self):
        bom = Bom("v1", "P01", {"M27": D(2)})
        result, = reconcile(START, 1, active_boms={"P01": bom}, material_units={"M27": "pza"},
                            product_forecasts={(START, "P01"): D(5)}, direct_forecasts={(START, "M27"): D(2)},
                            intraday=IntradayActivity({"P01": Fulfillment(D(2), False)},
                                                      {"M27": Fulfillment(D(8), False)}))
        row, = result.materials
        self.assertEqual(row.direct_pending, 0)
        self.assertEqual(row.known_quantity, 6)
        self.assertEqual(row.intraday_uncertain_sources, ("product/P01",))
        self.assertFalse(project((result,), {"M27": D(9)}).materials[0].days[0].complete)

    def test_missing_intraday_attribution_does_not_silently_subtract(self):
        result, = reconcile(START, 1, active_boms={}, material_units={"M27": "pza"},
                            direct_forecasts={(START, "M27"): D(6)}, intraday=IntradayActivity())
        row, = result.materials
        self.assertEqual(row.known_quantity, 6)
        self.assertEqual(row.intraday_uncertain_sources, ("direct/M27",))

    def test_horizon_and_duplicate_receipts_are_enforced(self):
        ninety = demands(*(D(0),) * 90)
        self.assertEqual(len(project(ninety, {"M27": D(0)}).materials[0].days), 90)
        with self.assertRaises(ValueError):
            project(ninety + ninety[:1], {"M27": D(0)})
        with self.assertRaises(ValueError):
            project((ninety[0], ninety[2]), {"M27": D(0)})
        with self.assertRaises(ValueError):
            project(ninety, {})
        receipt = PendingReceipt("duplicate", "M27", D(1), START, True)
        with self.assertRaisesRegex(ValueError, "repetida"):
            project(ninety, {"M27": D(0)}, (receipt, receipt))
