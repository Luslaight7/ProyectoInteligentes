"""Verifica ecuaciones, entrenamiento y recuperación del modelo propio."""

import itertools
import json
import math
import unittest

from app.ai.models.gradient_regression import GradientRegression, fit, mse_and_gradients


def linear_problem():
    rows = list(itertools.product((-2, 0, 2), (-3, 0, 3)))
    targets = [20 + 2 * first - 3 * second for first, second in rows]
    return rows, targets


class RegressionTests(unittest.TestCase):
    def test_analytical_gradients_match_finite_differences(self):
        matrix = ((1.0, 2.0), (-2.0, 0.5), (3.0, -1.0))
        targets = (7.0, 2.0, 9.0)
        weights, intercept = (0.7, -1.3), 2.0
        loss, gradient, gradient_intercept = mse_and_gradients(matrix, targets, weights, intercept)
        self.assertGreater(loss, 0)
        epsilon = 1e-5
        for index in range(len(weights)):
            higher, lower = list(weights), list(weights)
            higher[index] += epsilon
            lower[index] -= epsilon
            numeric = (mse_and_gradients(matrix, targets, higher, intercept)[0]
                       - mse_and_gradients(matrix, targets, lower, intercept)[0]) / (2 * epsilon)
            self.assertAlmostEqual(gradient[index], numeric, places=7)
        numeric_intercept = (mse_and_gradients(matrix, targets, weights, intercept + epsilon)[0]
                             - mse_and_gradients(matrix, targets, weights, intercept - epsilon)[0]) / (2 * epsilon)
        self.assertAlmostEqual(gradient_intercept, numeric_intercept, places=7)

    def test_recovers_known_weights_and_reduces_loss(self):
        rows, targets = linear_problem()
        result = fit(rows, targets)
        model = result.model
        self.assertTrue(result.converged)
        self.assertLess(result.loss_history[-1], 1e-10)
        self.assertTrue(all(after <= before for before, after in zip(
            result.loss_history, result.loss_history[1:])))
        self.assertAlmostEqual(model.weights[0] / model.scales[0], 2, places=6)
        self.assertAlmostEqual(model.weights[1] / model.scales[1], -3, places=6)
        self.assertAlmostEqual(model.intercept, 20, places=6)
        for actual, expected in zip(model.predict([(4, 0), (0, -4)]), (28, 32)):
            self.assertAlmostEqual(actual, expected, places=6)

    def test_centers_only_from_training_and_handles_constant_columns(self):
        result = fit([(2, 5), (4, 5), (6, 5)], [12, 14, 16])
        model = result.model
        self.assertEqual(model.means, (4, 5))
        self.assertAlmostEqual(model.scales[0], math.sqrt(8 / 3))
        self.assertEqual(model.scales[1], 1)
        self.assertEqual(model.weights[1], 0)
        artifact = model.to_dict()
        self.assertAlmostEqual(model.predict([(100, 5)])[0], 110, places=5)
        self.assertEqual(model.to_dict(), artifact)

    def test_deterministic_fit_and_json_roundtrip(self):
        rows, targets = linear_problem()
        result = fit(rows, targets)
        self.assertEqual(result, fit(rows, targets))
        artifact = json.loads(json.dumps(result.model.to_dict(), allow_nan=False))
        restored = GradientRegression.from_dict(artifact)
        self.assertEqual(restored, result.model)
        self.assertEqual(restored.predict(rows), result.model.predict(rows))

    def test_nonnegative_forecast_and_raw_linear_output(self):
        model = fit([(1,), (2,), (3,)], [1, 2, 3]).model
        self.assertAlmostEqual(model.predict_raw([(-2,)])[0], -2, places=6)
        self.assertEqual(model.predict([(-2,)])[0], 0)

    def test_divergent_rate_and_epoch_limit_are_distinct(self):
        rows, targets = linear_problem()
        with self.assertRaisesRegex(ValueError, "pérdida aumentó"):
            fit(rows, targets, learning_rate=2)
        result = fit(rows, targets, max_epochs=1)
        self.assertFalse(result.converged)
        self.assertEqual(len(result.loss_history), 2)

    def test_rejects_invalid_training_or_prediction(self):
        for rows, targets in (([], []), ([(1,)], [1]), ([(1,), (2, 3)], [1, 2]),
                              ([(1,), (2,)], [1]), ([(float("nan"),), (1,)], [0, 1])):
            with self.subTest(rows=rows, targets=targets), self.assertRaises(ValueError):
                fit(rows, targets)
        model = fit(*linear_problem()).model
        with self.assertRaisesRegex(ValueError, "número incorrecto"):
            model.predict([(1,)])
        with self.assertRaisesRegex(ValueError, "finitos"):
            model.predict([(1, float("inf"))])
        with self.assertRaisesRegex(ValueError, "incompatibles"):
            GradientRegression.from_dict(model.to_dict() | {"scales": [1, 0]})
