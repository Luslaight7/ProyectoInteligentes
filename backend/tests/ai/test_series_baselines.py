"""Cortes temporales y referencias de pronóstico sin dependencias de ML."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.ai.baselines import forecast_baseline
from app.ai.features import build_features
from app.ai.series import FILES, Observation, Series, load_history

CUT = date(2025, 5, 1)


def sample(offset, value, quality="observed", available_offset=None):
    day = CUT + timedelta(days=offset)
    available = day + timedelta(days=1) if available_offset is None else CUT + timedelta(days=available_offset)
    return Observation(day, None if value is None else Decimal(value), quality, available)


def example():
    return Series("product", "P01", "pza", (
        sample(-29, 200), sample(-7, 0), sample(-6, None, "missing"),
        sample(-4, 12), sample(-3, 2, "censored"), sample(-2, 100, available_offset=1),
        sample(-1, 8), sample(0, 999), sample(1, 999),
    ))


class BaselineTests(unittest.TestCase):
    def test_own_methods_compute_last_value_and_average_including_real_zero(self):
        series = example()
        naive = forecast_baseline(series, CUT, 7, "naive")[0]
        average = forecast_baseline(series, CUT, 7, "moving_average", min_for_average=3)[0]
        self.assertEqual((naive.predicted_quantity, naive.observations_used), (8, 1))
        self.assertEqual((average.predicted_quantity, average.observations_used), (Decimal(20) / 3, 3))

    def test_future_same_day_and_late_values_cannot_change_a_prediction_or_features(self):
        series = example()
        modified = replace(series, observations=tuple(
            replace(row, quantity=Decimal(100_000)) if row.day >= CUT or row.available_on > CUT else row
            for row in series.observations))
        for method in ("naive", "moving_average"):
            self.assertEqual(forecast_baseline(series, CUT, 7, method),
                             forecast_baseline(modified, CUT, 7, method))
        self.assertEqual(build_features(series, CUT), build_features(modified, CUT))

    def test_features_use_calendar_lags_and_leave_unknown_values_blank(self):
        result = build_features(example(), CUT)
        self.assertEqual(result.lags, (Decimal(8), Decimal(0), None, None))
        self.assertEqual(result.observed_counts, (3, 3))
        self.assertEqual(result.moving_means, (Decimal(20) / 3, Decimal(20) / 3))

    def test_sparse_or_censored_history_can_return_no_prediction(self):
        self.assertIsNone(forecast_baseline(example(), CUT, 1, "moving_average")[0].predicted_quantity)
        unavailable = Series("direct", "M18", "pza", (sample(-1, 0, "censored"), sample(-2, None, "missing")))
        self.assertIsNone(forecast_baseline(unavailable, CUT, 1, "naive")[0].predicted_quantity)
        zero = replace(unavailable, observations=(sample(-1, 0),))
        self.assertEqual(forecast_baseline(zero, CUT, 1, "naive")[0].predicted_quantity, 0)

    def test_horizon_boundaries_and_dates(self):
        result = forecast_baseline(example(), CUT, 90, "naive")
        self.assertEqual(len(result), 90)
        for horizon in (7, 30, 60, 90):
            row = result[horizon - 1]
            self.assertEqual((row.forecast_date, row.horizon_days), (CUT + timedelta(days=horizon - 1), horizon))
        for invalid in (0, 91, True):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "horizonte"):
                forecast_baseline(example(), CUT, invalid, "naive")


class HistoryTests(unittest.TestCase):
    def create_package(self, path):
        manifest = {"export_version": 1, "start_on": "2025-01-01", "end_on": "2025-01-03",
                    "periods": {}, "files": {}}
        for i, key in enumerate(("train", "validation", "test"), 1):
            day = f"2025-01-0{i}"
            manifest["periods"][key] = {"start_on": day, "end_on": day}
        for kind, name in FILES.items():
            code, unit = ("P01", "pza") if kind == "product" else ("M01", "kg")
            content = ("day,series_code,unit,observed_quantity,quality,available_on\n"
                       f"2025-01-01,{code},{unit},0,observed,2025-01-02\n"
                       f"2025-01-02,{code},{unit},,missing,2025-01-03\n"
                       f"2025-01-03,{code},{unit},2,censored,2025-01-04\n").encode()
            file = path / name
            file.parent.mkdir(exist_ok=True)
            file.write_bytes(content)
            manifest["files"][name] = {"sha256": sha256(content).hexdigest(), "rows": 3}
        (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    def test_can_load_without_truth_and_after_loading_still_filters_invalid_rows(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.create_package(root)
            history = load_history(root)
            self.assertEqual(len(history.series), 2)
            series = history.get_series("product", "P01")
            self.assertEqual(series.observed_before(date(2025, 1, 4)), {date(2025, 1, 1): Decimal(0)})

    def test_rejects_modified_observations_and_overlapping_periods(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = self.create_package(root)
            (root / FILES["product"]).write_text("modified", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "modificado"):
                load_history(root)
            manifest["periods"]["validation"]["start_on"] = "2025-01-01"
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "solaparse"):
                load_history(root)
