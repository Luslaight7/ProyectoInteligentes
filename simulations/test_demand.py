"""Propiedades observables de los escenarios y de la demanda diaria."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
import unittest

from simulations.catalog import load_catalog
from simulations.demand import generate_demand


class DemandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.history = generate_demand(cls.catalog)

    def series(self, code):
        return [row for row in self.history.products if row.product_code == code]

    def test_full_calendar_and_unique_rows(self):
        self.assertEqual(len(self.history.products), 4386)
        self.assertEqual(len(self.history.direct_materials), 21930)
        days = set(self.catalog.days())
        self.assertEqual(
            {(row.day, row.product_code) for row in self.history.products},
            {(day, item.code) for day in days for item in self.catalog.products},
        )
        self.assertEqual(
            {(row.day, row.material_code) for row in self.history.direct_materials},
            {(day, item.code) for day in days for item in self.catalog.materials},
        )
        self.assertIn(date(2024, 2, 29), days)

    def test_same_seed_reproduces_results_and_different_seed_varies_them(self):
        self.assertEqual(self.history, generate_demand(self.catalog, seed=self.catalog.seed))
        alternate = generate_demand(self.catalog, seed=self.catalog.seed + 1)
        self.assertNotEqual(self.history.products, alternate.products)
        self.assertNotEqual(self.history.direct_materials, alternate.direct_materials)
        self.assertEqual(self.history.generator_version, alternate.generator_version)

    def test_catalog_reordering_does_not_change_the_history(self):
        reordered = replace(self.catalog, products=self.catalog.products[::-1],
                            materials=self.catalog.materials[::-1])
        self.assertEqual(self.history, generate_demand(reordered))

    def test_stability_growth_and_decline(self):
        def difference(code):
            quantities = [row.requested_quantity for row in self.series(code)]
            return sum(quantities[-84:]) - sum(quantities[:84])

        self.assertLess(abs(difference("P01")), 84)
        self.assertGreater(difference("P02"), 84 * 12)
        self.assertLess(difference("P03"), -84 * 12)

    def test_seasonality_repeats_in_both_years(self):
        rows = self.series("P04")
        for year in (2024, 2025):
            with self.subTest(year=year):
                monthly = {
                    month: sum(row.requested_quantity for row in rows if (row.day.year, row.day.month) == (year, month))
                    for month in (1, 7)
                }
                self.assertGreater(monthly[7] - monthly[1], 31 * 7)

    def test_isolated_spikes_intermittency_and_weekend_demand(self):
        rows = self.series("P05")
        self.assertEqual(sum(row.injected_spike for row in rows), 4)
        self.assertGreater(min(row.requested_quantity for row in rows if row.injected_spike),
                           max(row.requested_quantity for row in rows if not row.injected_spike))
        intermittent = self.series("P06")
        self.assertTrue(any(row.requested_quantity == 0 for row in intermittent))
        self.assertTrue(any(row.requested_quantity > 0 and row.day.weekday() >= 5 for row in intermittent))
        self.assertTrue(all(row.requested_quantity >= 0 for row in self.history.products))

    def test_direct_demand_is_independent_and_respects_base_units(self):
        self.assertTrue(any(row.material_code == "M27" and row.requested_quantity > 0
                            for row in self.history.direct_materials))
        self.assertTrue(all(row.requested_quantity == 0 for row in self.history.direct_materials
                            if row.material_code == "M01"))
        self.assertTrue(any(row.unit == "kg" and row.requested_quantity % 1 != 0
                            for row in self.history.direct_materials))
        for row in self.history.direct_materials:
            self.assertIsInstance(row.requested_quantity, Decimal)
            self.assertGreaterEqual(row.requested_quantity, 0)
            self.assertEqual(row.requested_quantity, row.requested_quantity.quantize(Decimal("0.001")))
            if row.unit == "pza":
                self.assertEqual(row.requested_quantity, row.requested_quantity.to_integral_value())

    def test_invalid_seed(self):
        for seed in (-1, True, "123"):
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, "semilla"):
                generate_demand(self.catalog, seed=seed)
