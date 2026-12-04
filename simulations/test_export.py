"""Comprueba reproducibilidad, controles de calidad y aislamiento de la verdad."""

import csv
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simulations.catalog import load_catalog
from simulations.export import (
    DIRECT_OBSERVATIONS, PRODUCT_OBSERVATIONS, export_history, file_hash, validate_export,
)
from simulations.operations import simulate
from simulations.quality import build_observations, observed_as_of, temporal_periods


class QualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.history = simulate(cls.catalog)
        cls.products, cls.direct = build_observations(cls.catalog, cls.history)

    def test_stockout_is_censored_and_demand_truth_remains_positive(self):
        index = next(i for i, row in enumerate(self.products)
                     if row.series_code == "P04" and row.day == self.catalog.start_on)
        self.assertEqual(self.products[index].quality, "censored")
        self.assertEqual(self.products[index].observed_quantity, 0)
        self.assertGreater(self.history.product_service[index].requested_quantity, 0)

    def test_missing_record_is_distinct_from_an_observed_zero(self):
        self.assertEqual(sum(row.quality == "missing" and row.observed_quantity is None
                             for row in self.products), 1)
        self.assertEqual(sum(row.quality == "missing" and row.observed_quantity is None
                             for row in self.direct), 1)
        self.assertTrue(any(row.quality == "observed" and row.observed_quantity == 0 for row in self.products))

    def test_cutoff_at_start_of_day_excludes_same_day_and_future(self):
        cutoff = date(2025, 5, 1)
        known = observed_as_of(self.products, cutoff)
        self.assertEqual(max(row.day for row in known), cutoff - timedelta(days=1))
        self.assertTrue(all(row.available_on <= cutoff for row in known))
        self.assertTrue(any(row.quality == "missing" for row in known))

    def test_periods_cover_all_days_in_order(self):
        train, validation, test = temporal_periods(self.catalog).values()
        self.assertEqual(train.start_on, date(2024, 1, 1))
        self.assertEqual(train.end_on, date(2025, 4, 30))
        self.assertEqual(validation.start_on, train.end_on + timedelta(days=1))
        self.assertEqual(validation.end_on, date(2025, 9, 30))
        self.assertEqual(test.start_on, validation.end_on + timedelta(days=1))
        self.assertEqual(test.end_on, date(2025, 12, 31))


class ExportTests(unittest.TestCase):
    def test_exports_are_identical_and_inputs_exclude_truth(self):
        with TemporaryDirectory() as directory:
            first = Path(directory) / "first"
            second = Path(directory) / "second"
            first_manifest = export_history(first)
            self.assertEqual(first_manifest, export_history(second))
            for name in first_manifest["files"].keys() | {"manifest.json"}:
                self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
            for name in (PRODUCT_OBSERVATIONS, DIRECT_OBSERVATIONS):
                with (first / name).open(encoding="utf-8", newline="") as source:
                    reader = csv.DictReader(source)
                    self.assertNotIn("requested_quantity", reader.fieldnames)
                    self.assertNotIn("injected_spike", reader.fieldnames)
                    rows = list(reader)
                self.assertTrue(any(row["quality"] == "missing" and row["observed_quantity"] == "" for row in rows))
                self.assertTrue(any(row["quality"] == "observed" and row["observed_quantity"] == "0" for row in rows))
            with self.assertRaises(FileExistsError):
                export_history(first)
            self.assertEqual(first_manifest, validate_export(first))

    def test_tampered_file_is_detected(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "history"
            export_history(output)
            with (output / DIRECT_OBSERVATIONS).open("a", encoding="utf-8") as stream:
                stream.write("modified")
            with self.assertRaisesRegex(ValueError, "modificado"):
                validate_export(output)

    def test_semantic_quality_violations_are_detected_even_if_hashes_match(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "history"
            manifest = export_history(output)
            path = output / PRODUCT_OBSERVATIONS
            original = path.read_text(encoding="utf-8")
            changed = original.replace(",pza,,missing,", ",pza,0,missing,", 1)
            self.assertNotEqual(original, changed)
            path.write_bytes(changed.encode("utf-8"))
            manifest["files"][PRODUCT_OBSERVATIONS]["sha256"] = file_hash(path)
            (output / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "incompatible con su calidad"):
                validate_export(output)
