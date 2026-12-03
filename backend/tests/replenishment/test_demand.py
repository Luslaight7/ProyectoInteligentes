"""Conciliación diaria y trazabilidad de demanda planeada, adicional y directa."""

from datetime import date, timedelta
from decimal import Decimal as D
import unittest

from app.replenishment.demand import Bom, ConfirmedPlan, reconcile

MONDAY = date(2026, 11, 30)
TUESDAY = MONDAY + timedelta(days=1)
BOM_1 = Bom("v1", "P01", {"M27": D("8")})
BOM_2 = Bom("v2", "P01", {"M27": D("10")})


def single(*, plans=(), forecasts=None, active=BOM_2, direct=None):
    return reconcile(MONDAY, 1, active_boms={"P01": active}, material_units={"M27": "pza"},
                     plans=plans, product_forecasts=forecasts, direct_forecasts=direct)[0]


class DemandTests(unittest.TestCase):
    def test_forecast_above_confirmed_uses_only_additional_units_for_current_bom(self):
        plan = ConfirmedPlan("plan", MONDAY, "P01", 100, BOM_1)
        day = single(plans=(plan,), forecasts={(MONDAY, "P01"): D(150)}, direct={(MONDAY, "M27"): D(0)})
        product, = day.products
        material, = day.materials
        self.assertEqual((product.total_units, product.additional_units, product.additional_bom_id), (150, 50, "v2"))
        self.assertEqual((material.known_quantity, material.confirmed_pending, material.additional_estimated),
                         (1300, 800, 500))
        self.assertEqual([(part.origin, part.plan_id, part.bom_version_id) for part in material.contributions],
                         [("plan", "plan", "v1"), ("additional_product", None, "v2")])
        self.assertTrue(day.complete)

    def test_plan_above_forecast_and_zero_are_valid_even_without_current_bom(self):
        plan = ConfirmedPlan("plan", MONDAY, "P01", 180, BOM_1)
        day = single(plans=(plan,), active=None, forecasts={(MONDAY, "P01"): D(150)},
                     direct={(MONDAY, "M27"): D(0)})
        self.assertEqual((day.products[0].total_units, day.products[0].additional_units), (180, 0))
        self.assertTrue(day.complete)
        zero = single(active=None, forecasts={(MONDAY, "P01"): D(0)}, direct={(MONDAY, "M27"): D(0)})
        self.assertTrue(zero.complete)
        self.assertEqual(zero.materials[0].known_quantity, 0)

    def test_forecasts_are_not_reconciled_across_dates(self):
        plan = ConfirmedPlan("plan", TUESDAY, "P01", 100, BOM_1)
        mon, tue = reconcile(MONDAY, 2, active_boms={"P01": BOM_2}, material_units={"M27": "pza"},
                             plans=(plan,), product_forecasts={(MONDAY, "P01"): D(100), (TUESDAY, "P01"): D(0)})
        self.assertEqual((mon.products[0].additional_units, mon.materials[0].known_quantity), (100, 1000))
        self.assertEqual((tue.products[0].confirmed_units, tue.materials[0].known_quantity), (100, 800))

    def test_shared_material_and_direct_forecast_exclude_physical_consumption_already_counted(self):
        first = ConfirmedPlan("A", MONDAY, "P01", 10, BOM_1, {"M27": D(30), "M99": D(6)})
        bom_p02 = Bom("p2-v1", "P02", {"M27": D(5)})
        second = ConfirmedPlan("B", MONDAY, "P02", 10, bom_p02)
        day, = reconcile(MONDAY, 1, active_boms={"P01": BOM_2, "P02": bom_p02},
                         material_units={"M27": "pza", "M99": "pza"}, plans=(first, second),
                         product_forecasts={(MONDAY, "P01"): D(10), (MONDAY, "P02"): D(10)},
                         direct_forecasts={(MONDAY, "M27"): D(30), (MONDAY, "M99"): D(0)})
        material, removed = day.materials
        self.assertEqual((material.confirmed_pending, material.direct_forecast, material.known_quantity), (100, 30, 130))
        self.assertEqual([part.origin for part in material.contributions], ["plan", "plan", "direct"])
        self.assertEqual(removed.known_quantity, 0)

    def test_excess_consumption_does_not_reduce_forecast_or_create_a_return(self):
        plan = ConfirmedPlan("A", MONDAY, "P01", 1, BOM_1, {"M27": D(12)})
        day = single(plans=(plan,), forecasts={(MONDAY, "P01"): D("1.5")}, direct={(MONDAY, "M27"): D("0.25")})
        material = day.materials[0]
        self.assertEqual((material.confirmed_pending, material.additional_estimated, material.known_quantity),
                         (0, 5, D("5.25")))

    def test_unknown_forecast_keeps_plan_and_does_not_invent_demand(self):
        day = single(plans=(ConfirmedPlan("A", MONDAY, "P01", 2, BOM_1),))
        self.assertEqual(day.products[0].additional_status, "unknown_forecast")
        self.assertIsNone(day.products[0].total_units)
        self.assertEqual(day.products[0].confirmed_units, 2)
        self.assertEqual(day.materials[0].known_quantity, 16)
        self.assertIsNone(day.materials[0].direct_forecast)
        self.assertFalse(day.complete)

    def test_missing_bom_preserves_additional_product_units_as_unallocated(self):
        day = single(active=None, forecasts={(MONDAY, "P01"): D(3)}, direct={(MONDAY, "M27"): D(0)})
        self.assertEqual(day.products[0].additional_units, 3)
        self.assertEqual(day.products[0].additional_status, "missing_bom")
        self.assertEqual(day.unallocated_products, ("P01",))
        self.assertFalse(day.materials[0].complete)

    def test_rejects_out_of_scope_and_unstable_references(self):
        plan = ConfirmedPlan("A", MONDAY, "P01", 2, BOM_1)
        for options in (
            {"plans": (plan, plan)}, {"forecasts": {(TUESDAY, "P01"): D(1)}},
            {"forecasts": {(MONDAY, "P01"): D("NaN")}}, {"forecasts": {(MONDAY, "P01"): 1.5}},
            {"active": Bom("v2", "P99", {"M27": D(1)})}, {"active": Bom("v2", "P01", {"M27": D("0.5")})},
            {"active": Bom("v1", "P01", {"M27": D(10)}), "plans": (plan,)},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                single(**options)
        with self.assertRaises(ValueError):
            reconcile(MONDAY, 91, active_boms={}, material_units={})
