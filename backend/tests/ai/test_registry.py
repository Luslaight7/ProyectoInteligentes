"""Versionado y prioridad de respaldo del pronóstico."""

from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.ai.evaluation import HORIZONS, METHODS
from app.ai.forecasting import FEATURE_VERSION
from app.ai.models.regression_tree import Node, RegressionTree
from app.ai.registry import REGISTRY_VERSION, canonical, forecast, series_folder, validate_selection
from app.ai.series import Observation, Series

CUT = date(2025, 1, 1)


def series(count=12):
    return Series("product", "P01", "pza", tuple(
        Observation(CUT - timedelta(days=offset), Decimal(9), "observed", CUT - timedelta(days=offset - 1))
        for offset in range(count, 0, -1)))


def save(root, data, trained, value=None, *, candidate="regression_tree/recursive", **changes):
    folder = series_folder(root, data)
    folder.mkdir(parents=True, exist_ok=True)
    artifact = RegressionTree(10, Node(value, 80, 0)).to_dict() if value is not None else None
    payload = {"registry_version": REGISTRY_VERSION, "feature_version": FEATURE_VERSION,
               "kind": data.kind, "code": data.code, "unit": data.unit,
               "series_start": data.observations[0].day.isoformat(), "training_cutoff": trained.isoformat(),
               "candidate": candidate, "artifact": artifact} | changes
    version = sha256(canonical(payload)).hexdigest()
    path = folder / f"{trained.isoformat()}.json"
    path.write_bytes(canonical({"payload": payload, "model_version": version}))
    return path, version


class RegistryTests(unittest.TestCase):
    def test_active_version_selected_and_future_version_never_used(self):
        data = series()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            save(root, data, CUT - timedelta(days=1), 15)
            _, chosen = save(root, data, CUT, 21)
            save(root, data, CUT + timedelta(days=1), 50)
            points = forecast(data, CUT, 90, root)
            self.assertEqual(len(points), 90)
            self.assertEqual((points[0].predicted_qty, points[0].model_version), (21, chosen))
            self.assertEqual((points[0].training_cutoff, points[0].quality_status), (CUT, "validated_model"))
            self.assertEqual(points[-1].forecast_date, CUT + timedelta(days=89))

    def test_corrupted_and_incompatible_model_fall_back_to_previous(self):
        data = series()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _, older = save(root, data, CUT - timedelta(days=2), 15)
            save(root, data, CUT - timedelta(days=1), 17, feature_version=999)
            active, _ = save(root, data, CUT, 21)
            active.write_text("half-written", encoding="utf-8")
            point, = forecast(data, CUT, 1, root)
            self.assertEqual((point.predicted_qty, point.model_version), (15, older))
            self.assertEqual(point.quality_status, "previous_validated_model")

    def test_baseline_fallback_and_no_false_zero(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = series()
            initial, = forecast(data, CUT, 1, root)
            self.assertEqual((initial.predicted_qty, initial.method, initial.quality_status),
                             (9, "moving_average", "baseline"))
            save(root, data, CUT, candidate="naive")
            point, = forecast(data, CUT, 1, root)
            self.assertEqual((point.predicted_qty, point.method), (9, "naive"))
            empty = Series("direct", "M01", "pza", ())
            point, = forecast(empty, CUT, 1, root)
            self.assertIsNone(point.predicted_qty)
            self.assertEqual(point.quality_status, "unavailable")

    def test_baseline_experiment_keeps_previous_validated_model(self):
        data = series()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _, older = save(root, data, CUT - timedelta(days=1), 15)
            save(root, data, CUT, candidate="naive")
            point, = forecast(data, CUT, 1, root)
            self.assertEqual((point.predicted_qty, point.model_version, point.quality_status),
                             (15, older, "previous_validated_model"))

    def test_selection_requires_validation_evidence_and_ignores_test(self):
        winner = "regression_tree/direct"
        row = {"selected_on_validation": winner, "validation": {
            method: {str(h): {"samples": 3, "mae": 1 if method == winner else 2, "bias": 0, "wape": 0.1}
                     for h in HORIZONS} for method in METHODS}, "test": "ignored"}
        self.assertEqual(validate_selection(row, 3)[0], winner)
        row["selected_on_validation"] = "naive"
        with self.assertRaisesRegex(ValueError, "ganador"):
            validate_selection(row, 3)

    def test_paths_and_horizons_are_checked(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "Identificador"):
                forecast(Series("product", "../outside", "pza", ()), CUT, 1, root)
            with self.assertRaisesRegex(ValueError, "horizonte"):
                forecast(series(), CUT, 91, root)
