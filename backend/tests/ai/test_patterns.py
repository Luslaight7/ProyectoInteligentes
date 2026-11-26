"""Patrones controlados y disponibilidad de evidencia por fecha."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
import unittest

from app.ai.patterns import PatternThresholds, detect_patterns
from app.ai.series import Observation, Series

START = date(2024, 1, 1)
LENGTH = 182
CUTOFF = START + timedelta(days=LENGTH)


def series_from(rule, count=LENGTH, unit="pza"):
    rows = []
    for offset in range(count):
        day = START + timedelta(days=offset)
        rows.append(Observation(day, Decimal(rule(offset)), "observed", day + timedelta(days=1)))
    return Series("direct", "M01", unit, tuple(rows))


class PatternTests(unittest.TestCase):
    def test_trend_identifies_growth_decline_and_stability(self):
        for label, rule, slope in (
            ("rising", lambda i: 10 + i, 1),
            ("falling", lambda i: 200 - i, -1),
            ("stable", lambda i: 15, 0),
        ):
            with self.subTest(label=label):
                result = detect_patterns(series_from(rule), CUTOFF).trend
                self.assertEqual(result.label, label)
                self.assertEqual(result.weeks_used, 24)
                self.assertAlmostEqual(result.slope_per_day, slope)

    def test_periodic_signal_and_isolated_spike_do_not_imply_a_trend(self):
        def rule(i):
            weekly = (16, 14, 16, 12, 10, 7, 5)[i % 7]
            return weekly + (28 if i == LENGTH - 1 else 0)

        result = detect_patterns(series_from(rule), CUTOFF)
        self.assertEqual(result.trend.label, "stable")
        self.assertEqual(result.seasonality.period_days, 7)
        self.assertEqual(result.anomaly.method, "absolute_zero_mad")
        self.assertEqual(result.anomaly.label, "high")
        self.assertEqual(result.anomaly.typical_quantity, 5)
        self.assertEqual(result.anomaly.samples, 8)
        self.assertEqual(result.regime.label, "stable")

    def test_28_day_cycle_is_not_confused_with_weekly(self):
        result = detect_patterns(series_from(lambda i: 30 if i % 28 < 7 else 10), CUTOFF)
        self.assertEqual(result.seasonality.period_days, 28)
        self.assertLess(result.seasonality.lags[0].correlation, result.seasonality.threshold)
        self.assertGreater(result.seasonality.lags[1].correlation, 0.99)

    def test_low_anomaly_uses_mad_when_reference_varies(self):
        result = detect_patterns(series_from(lambda i: 1 if i == LENGTH - 1 else 20 + i // 7 % 5), CUTOFF)
        self.assertEqual(result.anomaly.method, "mad")
        self.assertEqual(result.anomaly.label, "low")
        self.assertGreater(result.anomaly.mad, 0)
        self.assertLess(result.anomaly.score, -3.5)

    def test_change_in_level_is_distinct_from_one_spike(self):
        higher = detect_patterns(series_from(lambda i: 25 if i >= LENGTH - 28 else 10), CUTOFF)
        lower = detect_patterns(series_from(lambda i: 4 if i >= LENGTH - 28 else 10), CUTOFF)
        self.assertEqual(higher.regime.label, "possible_increase")
        self.assertEqual(lower.regime.label, "possible_decrease")
        self.assertEqual((higher.regime.previous_median, higher.regime.recent_median), (10, 25))

    def test_missing_censored_and_future_values_cannot_create_a_signal(self):
        base = series_from(lambda _: 10)
        change = (
            replace(base.observations[-2], quantity=Decimal(1000), quality="censored"),
            replace(base.observations[-1], quantity=None, quality="missing"),
            Observation(CUTOFF, Decimal(1000), "observed", CUTOFF + timedelta(days=1)),
        )
        late = replace(base.observations[-3], quantity=Decimal(900), available_on=CUTOFF + timedelta(days=1))
        combined = replace(base, observations=base.observations[:-3] + (late,) + change)
        report = detect_patterns(combined, CUTOFF)
        self.assertEqual(report.anomaly.label, "insufficient_data")
        self.assertEqual(report.trend.label, "stable")
        self.assertIsNone(report.seasonality.period_days)
        sparse = series_from(lambda _: 10, count=5)
        limited = detect_patterns(sparse, START + timedelta(days=5))
        self.assertEqual(limited.trend.label, "insufficient_data")
        self.assertEqual(limited.regime.label, "insufficient_data")
        self.assertTrue(all(lag.correlation is None for lag in limited.seasonality.lags))

    def test_zero_mad_keeps_small_measurement_changes_out_of_anomalies(self):
        result = detect_patterns(series_from(lambda i: 1 if i == LENGTH - 1 else 0), CUTOFF)
        self.assertEqual(result.anomaly.label, "normal")
        self.assertEqual(result.anomaly.threshold, 2)
        with self.assertRaisesRegex(ValueError, "umbrales"):
            PatternThresholds(season_correlation=1.1)
