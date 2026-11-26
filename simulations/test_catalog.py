"""Comprueba el catálogo aprobado y fallos típicos de integridad."""

from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simulations.catalog import CATALOG_PATH, load_catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

    def load_json(self, raw):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(raw, encoding="utf-8")
            return load_catalog(path)

    def test_approved_catalog_and_inclusive_calendar(self):
        catalog = load_catalog()
        days = tuple(catalog.days())
        self.assertEqual((len(catalog.products), len(catalog.materials)), (6, 30))
        self.assertEqual((days[0], days[-1]), (date(2024, 1, 1), date(2025, 12, 31)))
        self.assertEqual(len(days), 731)
        self.assertIn(date(2024, 2, 29), days)
        self.assertEqual(catalog.seed, 20261125)
        self.assertEqual(catalog, load_catalog())

    def test_bom_selection_uses_the_version_effective_on_the_day(self):
        product = load_catalog().products[0]
        v1 = product.bom_on(date(2024, 12, 31))
        v2 = product.bom_on(date(2025, 1, 1))
        self.assertEqual((v1.number, v2.number), (1, 2))
        quantities = [{line.material_code: line.quantity for line in bom.lines} for bom in (v1, v2)]
        self.assertEqual([lines.pop("M27") for lines in quantities], [Decimal("8"), Decimal("10")])
        self.assertEqual(*quantities)
        with self.assertRaisesRegex(ValueError, "no tiene BOM vigente"):
            product.bom_on(date(2023, 12, 31))

    def test_rejects_invalid_quantities(self):
        lines = self.raw["products"][0]["bom_versions"][0]["lines"]
        for code, value in [("M27", "0.5"), ("M04", "0.1234"), ("M04", "-1"), ("M04", "0"), ("M04", 0.5)]:
            with self.subTest(code=code, value=value):
                previous = lines[code]
                lines[code] = value
                with self.assertRaisesRegex(ValueError, "Cantidad"):
                    self.load_json(json.dumps(self.raw))
                lines[code] = previous

    def test_rejects_unknown_material(self):
        self.raw["products"][0]["bom_versions"][0]["lines"]["M99"] = "1"
        with self.assertRaisesRegex(ValueError, "Material desconocido"):
            self.load_json(json.dumps(self.raw))

    def test_rejects_duplicate_json_fields(self):
        raw = CATALOG_PATH.read_text(encoding="utf-8").replace('"M27":"8"', '"M27":"8","M27":"9"', 1)
        with self.assertRaisesRegex(ValueError, "Campo repetido"):
            self.load_json(raw)

    def test_rejects_duplicate_material_ids(self):
        self.raw["materials"][1]["code"] = "M01"
        with self.assertRaisesRegex(ValueError, "códigos M"):
            self.load_json(json.dumps(self.raw))

    def test_rejects_catalog_without_a_version_at_the_start(self):
        self.raw["products"][0]["bom_versions"].pop(0)
        with self.assertRaisesRegex(ValueError, "BOM inicial"):
            self.load_json(json.dumps(self.raw))

    def test_rejects_ambiguous_dates_and_short_calendar(self):
        versions = self.raw["products"][0]["bom_versions"]
        versions[1]["effective_on"] = versions[0]["effective_on"]
        with self.assertRaisesRegex(ValueError, "orden ascendente"):
            self.load_json(json.dumps(self.raw))
        self.raw["end_on"] = "2025-12-30"
        with self.assertRaisesRegex(ValueError, "24 meses"):
            self.load_json(json.dumps(self.raw))
