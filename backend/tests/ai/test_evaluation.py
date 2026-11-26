"""Pronóstico multidiario, métricas y evaluación sin datos futuros."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
import unittest

from app.ai.evaluation import HORIZONS, METHODS, Metrics, measure, rolling_cutoffs, score_series, select_method
from app.ai.forecasting import fit_candidate, predict_days, training_rows
from app.ai.series import Observation, Period, Series

START = date(2024, 1, 1)
CUTOFF = date(2024, 7, 1)


def history():
    rows = []
    for offset in range(230):
        day = START + timedelta(days=offset)
        rows.append(Observation(day, Decimal(10 + day.weekday()), "observed", day + timedelta(days=1)))
    return Series("product", "P01", "pza", tuple(rows))


class EvaluationTests(unittest.TestCase):
    def test_mae_wape_bias_and_undefined_values(self):
        metrics = measure([(5, 3), (10, 13)])
        self.assertEqual(metrics, Metrics(2, 2.5, 1 / 3, 0.5))
        self.assertEqual(measure([(0, 3)]), Metrics(1, 3, None, 3))
        self.assertEqual(measure([]), Metrics(0, None, None, None))
        with self.assertRaises(ValueError):
            measure([(5, float("nan"))])

    def test_windows_are_chronological_with_full_horizon_in_partition(self):
        validation = Period(date(2025, 5, 1), date(2025, 9, 30))
        test = Period(date(2025, 10, 1), date(2025, 12, 31))
        self.assertEqual(rolling_cutoffs(validation),
                         (date(2025, 5, 1), date(2025, 6, 1), date(2025, 7, 1)))
        self.assertEqual(rolling_cutoffs(test), (date(2025, 10, 1),))

    def test_future_and_late_rows_do_not_change_training_rows_or_predictions(self):
        data = history()
        modified = replace(data, observations=tuple(
            replace(row, quantity=Decimal(9999)) if row.day >= CUTOFF else row for row in data.observations))
        delayed_row = replace(data.observations[-60], available_on=CUTOFF + timedelta(days=1))
        delayed = replace(data, observations=data.observations[:-60] + (delayed_row,) + data.observations[-59:])
        modified_delayed = replace(delayed, observations=tuple(
            replace(row, quantity=Decimal(9999)) if row.available_on > CUTOFF else row
            for row in delayed.observations))
        for strategy in ("recursive", "direct"):
            with self.subTest(strategy=strategy):
                train = training_rows(data, CUTOFF, strategy)
                self.assertEqual(train, training_rows(modified, CUTOFF, strategy))
                self.assertEqual(training_rows(delayed, CUTOFF, strategy),
                                 training_rows(modified_delayed, CUTOFF, strategy))
                for method in ("gradient_regression", "regression_tree"):
                    model = fit_candidate(*train, method)
                    result = predict_days(model, data, CUTOFF, 90, strategy)
                    self.assertEqual(result, predict_days(model, modified, CUTOFF, 90, strategy))
                    self.assertEqual(len(result), 90)

    def test_recursive_lag_uses_previous_prediction_and_direct_uses_fixed_history(self):
        class Probe:
            def __init__(self):
                self.rows = []

            def predict(self, rows):
                self.rows.extend(rows)
                return (30 + len(self.rows),)

        recursive, direct = Probe(), Probe()
        data = history()
        predict_days(recursive, data, CUTOFF, 3, "recursive")
        predict_days(direct, data, CUTOFF, 3, "direct")
        self.assertEqual([row[0] for row in recursive.rows], [16, 31, 32])
        self.assertEqual([row[0] for row in direct.rows], [16, 16, 16])
        self.assertEqual([row[-1] for row in direct.rows], [1, 2, 3])

    def test_score_uses_exact_horizon_and_selection_requires_full_coverage(self):
        predictions = {CUTOFF: {name: tuple(float(i) for i in range(1, 91)) for name in METHODS}}
        predictions[CUTOFF]["naive"] = None
        true_values = {("P01", CUTOFF + timedelta(days=horizon - 1)): horizon + 1 for horizon in HORIZONS}
        metrics = score_series(history(), predictions, true_values)
        self.assertEqual(metrics["moving_average"][60], Metrics(1, 1.0, 1 / 61, -1.0))
        self.assertEqual(metrics["naive"][60].samples, 0)
        self.assertEqual(select_method(metrics, 1), "moving_average")
        self.assertIsNone(select_method(metrics, 2))

    def test_insufficient_history_cannot_fit_or_forecast(self):
        limited = replace(history(), observations=history().observations[:3])
        self.assertIsNone(fit_candidate(*training_rows(limited, CUTOFF, "direct"), "regression_tree"))
        self.assertIsNone(predict_days(object(), limited, CUTOFF, 7, "recursive"))
