"""P80, plazo manual y stock de seguridad por material."""

from datetime import date, timedelta
from decimal import Decimal as D
import unittest

from app.replenishment.policy import (
    CompletedDelivery, LeadTime, MaterialError, MaterialSettings, MonthlyUsage,
    last_complete_months, lead_time, safety_stock,
)

CUTOFF = date(2026, 11, 30)


def received(*days):
    return tuple(CompletedDelivery(str(i), CUTOFF - timedelta(days=day + 1),
                                   CUTOFF - timedelta(days=1), "Recibido")
                 for i, day in enumerate(days))


def months(low=100, high=100):
    return tuple(MonthlyUsage(day, D(low if i < 6 else high))
                 for i, day in enumerate(last_complete_months(CUTOFF)))


def errors_for(spread, *, unit="pza"):
    issued = CUTOFF - timedelta(days=7)
    return tuple(MaterialError("M27", unit, issued + timedelta(days=i), issued,
                               issued - timedelta(days=1), D(100) + residual, D(100))
                 for i, residual in enumerate((-D(spread), D(spread))))


def reserve(usage, *, lead=1, minimum=None, errors=(), unit="pza", z=D("1.28")):
    return safety_stock("M27", unit, CUTOFF, LeadTime(lead, "manual" if lead is not None else "unknown", 0),
                        usage, errors, settings=MaterialSettings(minimum_stock=minimum, z=z))


class MaterialPolicyTests(unittest.TestCase):
    def test_fewer_than_five_deliveries_use_manual_or_unknown(self):
        deliveries = received(8, 9, 10, 11)
        partials = (
            CompletedDelivery("partial", CUTOFF - timedelta(days=20), CUTOFF, "Parcialmente recibido"),
            CompletedDelivery("cancelled-balance", CUTOFF - timedelta(days=20), CUTOFF, "Cerrado con saldo cancelado"),
            CompletedDelivery("after-cut", CUTOFF, CUTOFF + timedelta(days=1), "Recibido"),
        )
        self.assertEqual(lead_time(deliveries + partials, CUTOFF, manual_days=9), LeadTime(9, "manual", 4))
        self.assertEqual(lead_time(deliveries + partials, CUTOFF), LeadTime(None, "unknown", 4))

    def test_linear_p80_ceil_and_provisional_sample(self):
        result = lead_time(received(12, 8, 11, 10, 9), CUTOFF, manual_days=7)
        self.assertEqual(result, LeadTime(12, "p80", 5, D("11.2"), True))
        self.assertFalse(lead_time(received(*range(10)), CUTOFF).provisional)
        friday = date(2026, 11, 27)
        duration = lead_time((CompletedDelivery("A", friday, CUTOFF, "Recibido"),), CUTOFF, manual_days=3)
        self.assertEqual(friday + timedelta(days=duration.days), CUTOFF)

    def test_lead_time_rejects_duplicate_and_reversed_receipts(self):
        with self.assertRaisesRegex(ValueError, "repetida"):
            example = received(2)
            lead_time(example + example, CUTOFF)
        with self.assertRaisesRegex(ValueError, "anterior"):
            lead_time((CompletedDelivery("bad", CUTOFF, CUTOFF - timedelta(days=1), "Recibido"),), CUTOFF)

    def test_exact_twenty_percent_is_eligible_and_twenty_point_one_is_not(self):
        exact = reserve(months(80, 120), minimum=D(20))
        excessive = reserve(months("79.9", "120.1"), minimum=D(20))
        self.assertEqual(exact.monthly_cv, D("0.20"))
        self.assertTrue(exact.eligible)
        self.assertEqual((excessive.eligible, excessive.monthly_cv, excessive.quantity), (False, D("0.201"), 0))

    def test_latest_twelve_consecutive_valid_months_required_and_zero_means_are_distinct(self):
        recent = months()
        self.assertFalse(reserve(recent[:-1], minimum=D(10)).eligible)
        this_month = MonthlyUsage(CUTOFF.replace(day=1), D(100))
        self.assertFalse(reserve(recent[:-1] + (this_month,), minimum=D(10)).eligible)
        missing = MonthlyUsage(recent[-1].month, None)
        self.assertFalse(reserve(recent[:-1] + (missing,)).eligible)
        invalid = MonthlyUsage(recent[-1].month, D(100), complete=False)
        self.assertEqual(reserve(recent[:-1] + (invalid,)).eligibility_reason, "incomplete_months")
        self.assertEqual(reserve(months(0, 0)).eligibility_reason, "zero_mean")

    def test_hybrid_uses_maximum_and_rounds_up_to_material_unit(self):
        result = reserve(months(), minimum=D(20), errors=errors_for("27.34375"))
        self.assertEqual((result.dynamic, result.quantity), (35, 35))
        result = reserve(months(), minimum=D(100), errors=errors_for("58.59375"))
        self.assertEqual((result.dynamic, result.quantity), (75, 100))
        units = reserve(months(), errors=errors_for("11.09375"))
        self.assertEqual((units.dynamic, units.quantity), (D("14.2"), D(15)))
        kg = reserve(months(), unit="kg", errors=errors_for("1.111", unit="kg"))
        self.assertEqual((kg.dynamic, kg.quantity), (D("1.42208"), D("1.423")))

    def test_fallbacks_for_missing_error_minimum_or_lead(self):
        only_minimum = reserve(months(), minimum=D(20))
        self.assertEqual(only_minimum.quantity, 20)
        self.assertIn("insufficient_forecast_errors", only_minimum.warnings)
        self.assertIn("minimum_not_configured", reserve(months(), errors=errors_for(10)).warnings)
        result = reserve(months(), lead=None, errors=errors_for(10))
        self.assertIsNone(result.dynamic)
        self.assertIsNone(result.quantity)
        self.assertIn("incomplete_configuration", result.warnings)
        self.assertIn("unknown_lead_time", result.warnings)

    def test_sigma_filters_other_materials_invalid_cuts_and_duplicate_origins(self):
        first, second = errors_for(10)
        future = MaterialError("M27", "pza", CUTOFF, first.issued_on, first.trained_through, D(999), D(1))
        trained_on_target = MaterialError("M27", "pza", first.target_on, first.issued_on, first.target_on, D(999), D(1))
        wrong_unit = MaterialError("M27", "kg", first.target_on, first.issued_on, first.trained_through, D(999), D(1))
        earlier = MaterialError("M27", "pza", first.target_on, first.issued_on - timedelta(days=1),
                                first.trained_through - timedelta(days=1), D(999), D(1))
        result = reserve(months(), errors=(first, second, future, trained_on_target, wrong_unit, earlier, second))
        self.assertEqual((result.error_sigma, result.error_samples), (10, 2))
        self.assertIsNone(reserve(months(), errors=(first,)).error_sigma)

    def test_settings_are_per_material_and_distinguish_explicit_zero_from_missing(self):
        self.assertIsNone(MaterialSettings().coverage_days)
        settings = MaterialSettings(coverage_days=0, manual_lead_days=0, minimum_stock=D(0))
        self.assertEqual((settings.coverage_days, settings.manual_lead_days, settings.minimum_stock), (0, 0, 0))
        for config in ({"coverage_days": -1}, {"manual_lead_days": True}, {"minimum_stock": D(-1)}, {"z": D(0)}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                MaterialSettings(**config)
