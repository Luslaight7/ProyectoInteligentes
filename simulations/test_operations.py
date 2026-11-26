"""Verifica el historial simulado contra su demanda y su libro de movimientos."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import unittest

from simulations.catalog import load_catalog
from simulations.operations import simulate


class OperationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.history = simulate(cls.catalog)

    def test_history_is_reproducible(self):
        self.assertEqual(self.history, simulate(self.catalog, seed=self.catalog.seed))

    def test_movement_ledger_reconciles_daily_balances_and_units(self):
        inflows = {"opening", "receipt_in", "adjustment_in"}
        outflows = {"direct_out", "production_out", "adjustment_out", "supplier_return"}
        by_day = defaultdict(list)
        for movement in self.history.movements:
            by_day[movement.day, movement.material_code].append(movement)
        self.assertEqual(len(self.history.material_days), 731 * 30)
        last_balance = defaultdict(Decimal)
        for row in self.history.material_days:
            day, code = row.day, row.material_code
            balance = last_balance[code]
            self.assertEqual(row.opening_quantity, balance)
            for movement in by_day[day, code]:
                self.assertGreater(movement.quantity, 0)
                self.assertIn(movement.kind, inflows | outflows)
                self.assertEqual(movement.unit, row.unit)
                precision = Decimal("1") if row.unit == "pza" else Decimal("0.001")
                self.assertEqual(movement.quantity, movement.quantity.quantize(precision))
                balance += movement.quantity if movement.kind in inflows else -movement.quantity
                self.assertGreaterEqual(balance, 0)
                self.assertEqual(movement.balance_after, balance)
            self.assertEqual(row.closing_quantity, balance)
            last_balance[code] = balance

    def test_positive_demand_at_stockout_is_preserved(self):
        first = next(row for row in self.history.product_service
                     if row.day == self.catalog.start_on and row.product_code == "P04")
        self.assertGreater(first.requested_quantity, 0)
        self.assertEqual(first.fulfilled_quantity, 0)
        self.assertEqual(first.missing_from_stock, first.requested_quantity)
        self.assertEqual(first.limiting_materials, ("M18",))
        first_lot = next(row for row in self.history.material_days
                         if row.day == first.day and row.material_code == "M18")
        self.assertEqual(first_lot.closing_quantity, 0)
        self.assertGreater(first_lot.production_unissued, 0)
        for row in self.history.product_service:
            self.assertEqual(row.requested_quantity,
                             row.fulfilled_quantity + row.missing_from_stock + row.missing_from_plan)
        self.assertTrue(any(row.product_code == "P06" and row.requested_quantity == 0
                            and row.missing_from_stock == 0 for row in self.history.product_service))

    def test_plans_follow_calendar_and_pin_the_bom_known_when_created(self):
        saturday = [plan for plan in self.history.plans if plan.planned_on.weekday() >= 5]
        self.assertEqual(len(saturday), 1)
        self.assertEqual(saturday[0].planned_on.weekday(), 5)
        by_date = {plan.planned_on: plan for plan in self.history.plans if plan.product_code == "P01"}
        transition = by_date[date(2025, 1, 1)]
        self.assertEqual(transition.created_on, date(2024, 12, 31))
        self.assertEqual(transition.bom_version, 1)
        self.assertEqual(by_date[date(2025, 1, 2)].bom_version, 2)
        products = {product.code: product for product in self.catalog.products}
        issued = defaultdict(dict)
        for movement in self.history.movements:
            if movement.kind == "production_out":
                self.assertIn(movement.material_code, {item.code for item in self.catalog.materials})
                issued[movement.source_id][movement.material_code] = movement.quantity
        for plan in self.history.plans:
            bom = products[plan.product_code].bom_on(plan.created_on)
            self.assertEqual(plan.bom_version, bom.number)
            self.assertLessEqual(plan.created_on, plan.planned_on)
            expected = {line.material_code: plan.completed_quantity * line.quantity
                        for line in bom.lines if plan.completed_quantity > 0}
            self.assertEqual(issued[plan.plan_id], expected)

    def test_partial_receipts_link_to_the_order_and_are_available_after_consumption(self):
        orders = {order.reference: order for order in self.history.orders}
        deliveries = defaultdict(list)
        for receipt in self.history.receipts:
            order = orders[receipt.order_reference]
            self.assertLess(order.ordered_on, receipt.received_on)
            self.assertGreater(receipt.quantity, 0)
            deliveries[order.reference].append(receipt)
        for reference, receipts in deliveries.items():
            self.assertLessEqual(sum(row.quantity for row in receipts), orders[reference].quantity)
        delayed = next(row for row in self.history.orders if row.material_code == "M18")
        partial, completion = deliveries[delayed.reference]
        self.assertGreater(partial.received_on, delayed.expected_on)
        self.assertEqual(completion.received_on, partial.received_on + timedelta(days=2))
        self.assertEqual(partial.quantity + completion.quantity, delayed.quantity)
        before_receiving = next(row for row in self.history.product_service
                                if row.day == partial.received_on and row.product_code == "P04")
        if partial.received_on.weekday() < 5:
            self.assertEqual(before_receiving.fulfilled_quantity, 0)
        received = {row.source_id: row.quantity for row in self.history.movements if row.kind == "receipt_in"}
        self.assertEqual(received, {row.receipt_id: row.quantity for row in self.history.receipts})

    def test_direct_and_production_movements_stay_separate_from_adjustments_and_returns(self):
        movement_totals = defaultdict(Decimal)
        kinds = set()
        for movement in self.history.movements:
            movement_totals[movement.day, movement.material_code, movement.kind] += movement.quantity
            kinds.add(movement.kind)
        self.assertTrue({"adjustment_in", "adjustment_out", "supplier_return"} <= kinds)
        for row in self.history.material_days:
            self.assertEqual(row.direct_requested, row.direct_fulfilled + row.direct_missing)
            self.assertEqual(row.production_requested, row.production_issued + row.production_unissued)
            self.assertEqual(row.direct_fulfilled, movement_totals[row.day, row.material_code, "direct_out"])
            self.assertEqual(row.production_issued, movement_totals[row.day, row.material_code, "production_out"])
