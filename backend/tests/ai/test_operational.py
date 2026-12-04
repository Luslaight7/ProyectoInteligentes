"""Comparación de abastecimiento ficticia con las mismas entregas."""

from datetime import date
from decimal import Decimal
import unittest

from app.ai.operational import InventoryResult, material_demand, replay


def quantities(*values):
    return tuple(Decimal(value) for value in values)


class OperationalTests(unittest.TestCase):
    def test_receipt_on_day_is_applied_after_demand_and_shortage_is_separate(self):
        result = replay(Decimal(5), quantities(1, 1), quantities(8, 4), quantities(10, 0),
                        quantum=Decimal(1), arrival_index=0)
        self.assertEqual(result, InventoryResult(Decimal(0), Decimal(3), 1, Decimal(6)))

    def test_estimate_changes_only_hypothetical_order_and_rounds_up(self):
        common = (quantities(4, 4), quantities(0, 0))
        low = replay(Decimal(0), quantities("1.1", "2.1"), *common, quantum=Decimal(1), arrival_index=0)
        high = replay(Decimal(0), quantities("4.1", "5.1"), *common, quantum=Decimal(1), arrival_index=0)
        self.assertEqual(low, InventoryResult(Decimal(4), Decimal(4), 1, Decimal(0)))
        self.assertEqual(high, InventoryResult(Decimal(10), Decimal(4), 1, Decimal(6)))
        revised = replay(Decimal(0), quantities("1.1", "2.1"), quantities(8, 9), quantities(20, 40),
                         quantum=Decimal(1), arrival_index=0)
        self.assertEqual(revised.hypothetical_order, low.hypothetical_order)

    def test_bom_expansion_adds_only_the_direct_series(self):
        catalog = {"products": [
            {"code": "P1", "bom_versions": [{"effective_on": "2024-01-01", "lines": {"M1": "3"}},
                                            {"effective_on": "2025-01-01", "lines": {"M1": "4"}}]},
            {"code": "P2", "bom_versions": [{"effective_on": "2024-01-01", "lines": {"M1": "2"}}]},
        ], "materials": [{"code": "M1"}]}
        demand = {("product", "P1"): Decimal(5), ("product", "P2"): Decimal(2),
                  ("direct", "M1"): Decimal(1)}
        self.assertEqual(material_demand(catalog, date(2024, 12, 31), demand)["M1"], 20)
        self.assertEqual(material_demand(catalog, date(2025, 1, 1), demand)["M1"], 25)
