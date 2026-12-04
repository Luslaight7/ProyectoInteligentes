"""Cortes SSE y recorrido del árbol propio."""

from itertools import product
import json
import math
import unittest

from app.ai.models.regression_tree import RegressionTree, find_split, fit, prefix_sse


class RegressionTreeTests(unittest.TestCase):
    def test_recovers_known_segments_and_routes_equality_to_left(self):
        matrix = tuple(product(range(4), range(2)))
        labels = tuple(3 if first < 2 else 12 for first, _ in matrix)
        model = fit(matrix, labels, min_samples_leaf=2, min_samples_split=4)
        root = model.root
        self.assertEqual((root.feature_index, root.threshold), (0, 1.5))
        self.assertEqual((root.left.sample_count, root.right.sample_count), (4, 4))
        self.assertEqual((root.left.sse, root.right.sse), (0, 0))
        self.assertEqual(model.predict([(-10, 100), (1.5, 0), (1.51, 1), (100, 2)]), (3, 3, 12, 12))

    def test_best_cut_matches_direct_sse_calculation_with_duplicates(self):
        matrix = [(2, 6), (1, 7), (2, 5), (3, 1), (4, 2), (5, 2)]
        labels = [8, 2, 5, 10, 20, 19]
        split = find_split(matrix, labels, tuple(range(len(labels))), min_samples_leaf=2)

        def sse(values):
            mean = sum(values) / len(values)
            return sum((value - mean) ** 2 for value in values)

        losses = []
        for col in range(2):
            for threshold in sorted({row[col] for row in matrix})[:-1]:
                left = [label for row, label in zip(matrix, labels) if row[col] <= threshold]
                right = [label for row, label in zip(matrix, labels) if row[col] > threshold]
                if min(len(left), len(right)) >= 2:
                    losses.append(sse(left) + sse(right))
        self.assertAlmostEqual(split.loss, min(losses))
        self.assertTrue(all(matrix[i][split.feature_index] <= split.threshold for i in split.left))
        self.assertTrue(all(matrix[i][split.feature_index] > split.threshold for i in split.right))

    def test_repeated_values_one_feature_and_tie_break_are_deterministic(self):
        matrix = [(0, 0), (0, 0), (1, 1), (1, 1)]
        labels = [1, 1, 10, 10]
        split = find_split(matrix, labels, (0, 1, 2, 3), min_samples_leaf=1)
        self.assertEqual((split.feature_index, split.threshold), (0, 0.5))
        self.assertEqual(split.left, (0, 1))
        self.assertEqual(split.right, (2, 3))

    def test_constraints_and_constant_data_produce_a_leaf(self):
        rows, labels = [(0,), (1,), (2,), (3,)], [1, 1, 8, 8]
        for settings in ({"max_depth": 0}, {"min_samples_split": 5},
                         {"min_samples_leaf": 3}, {"min_gain": 100}):
            options = {"min_samples_leaf": 1, "min_samples_split": 2} | settings
            model = fit(rows, labels, **options)
            self.assertIsNone(model.root.feature_index)
            self.assertEqual(model.root.prediction, 4.5)
        self.assertIsNone(fit([(1,)] * 4, labels, min_samples_leaf=1, min_samples_split=2).root.feature_index)
        self.assertIsNone(fit(rows, [2] * 4, min_samples_leaf=1, min_samples_split=2).root.feature_index)

    def test_training_is_deterministic_and_tree_roundtrips(self):
        matrix, labels = [(value,) for value in range(8)], [0, 0, 3, 3, 7, 7, 20, 20]
        options = {"min_samples_leaf": 1, "min_samples_split": 2}
        tree = fit(matrix, labels, **options)
        self.assertEqual(tree, fit(matrix, labels, **options))
        restored = RegressionTree.from_dict(json.loads(json.dumps(tree.to_dict(), allow_nan=False)))
        self.assertEqual(tree, restored)
        self.assertEqual(restored.predict(matrix), tuple(labels))
        self.assertEqual(tree.to_dict(), restored.to_dict())

    def test_adjacent_floats_keep_children_disjoint_and_sse_is_stable(self):
        larger = math.nextafter(1.0, 2.0)
        matrix = [(1.0,), (larger,)]
        tree = fit(matrix, [3, 9], min_samples_leaf=1, min_samples_split=2)
        self.assertEqual(tree.predict(matrix), (3, 9))
        self.assertEqual(prefix_sse([1e12 + 1, 1e12 + 2, 1e12 + 3])[-1], 2)

    def test_invalid_data_and_prediction_are_rejected(self):
        for rows, labels in (([], []), ([(1,)], [0]), ([(1,), (2, 3)], [1, 2]),
                             ([(1,), (2,)], [1]), ([(1,), (float("nan"),)], [0, 1])):
            with self.subTest(rows=rows, labels=labels), self.assertRaises(ValueError):
                fit(rows, labels)
        tree = fit([(0,), (1,)], [-4, 4], min_samples_leaf=1, min_samples_split=2)
        self.assertEqual(tree.predict_raw([(0,)]), (-4,))
        self.assertEqual(tree.predict([(0,)]), (0,))
        with self.assertRaises(ValueError):
            tree.predict([(0, 0)])
        artifact = tree.to_dict()
        artifact["root"]["feature_index"] = 1
        with self.assertRaisesRegex(ValueError, "desconocida"):
            RegressionTree.from_dict(artifact)
