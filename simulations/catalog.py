"""Carga el catálogo ficticio y valida las recetas antes de simular."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
from typing import Iterator

CATALOG_PATH = Path(__file__).with_name("catalog.json")
UNITS = {"pza", "m", "kg"}
SCENARIOS = {"stable", "growth", "decline", "seasonal", "spikes", "intermittent"}


@dataclass(frozen=True)
class Material:
    code: str
    name: str
    unit: str


@dataclass(frozen=True)
class BomLine:
    material_code: str
    quantity: Decimal


@dataclass(frozen=True)
class BomVersion:
    number: int
    effective_on: date
    lines: tuple[BomLine, ...]


@dataclass(frozen=True)
class Product:
    code: str
    name: str
    scenario: str
    bom_versions: tuple[BomVersion, ...]

    def bom_on(self, day: date) -> BomVersion:
        for version in reversed(self.bom_versions):
            if version.effective_on <= day:
                return version
        raise ValueError(f"{self.code} no tiene BOM vigente el {day}")


@dataclass(frozen=True)
class Catalog:
    version: int
    seed: int
    start_on: date
    end_on: date
    materials: tuple[Material, ...]
    products: tuple[Product, ...]

    def days(self) -> Iterator[date]:
        count = (self.end_on - self.start_on).days + 1
        for offset in range(count):
            yield self.start_on + timedelta(days=offset)


def unique_json_fields(pairs):
    fields = {}
    for name, value in pairs:
        if name in fields:
            raise ValueError(f"Campo repetido en el catálogo: {name}")
        fields[name] = value
    return fields


def validate_codes(items, prefix, expected):
    codes = {item.code for item in items}
    if len(items) != expected or codes != {f"{prefix}{i:02d}" for i in range(1, expected + 1)}:
        raise ValueError(f"Se requieren {expected} códigos {prefix} distintos y consecutivos")
    if any(not isinstance(item.name, str) or not item.name.strip() for item in items):
        raise ValueError(f"Los registros {prefix} deben tener nombre")


def load_bom(raw_versions, materials, start_on, end_on):
    versions = []
    for number, raw in enumerate(raw_versions, start=1):
        effective_on = date.fromisoformat(raw["effective_on"])
        if not start_on <= effective_on <= end_on or (versions and effective_on <= versions[-1].effective_on):
            raise ValueError("Las fechas de BOM deben estar dentro del período y en orden ascendente")
        lines = []
        for code, value in raw["lines"].items():
            if code not in materials:
                raise ValueError(f"Material desconocido en BOM: {code}")
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", value):
                raise ValueError(f"Cantidad inválida en BOM para {code}")
            quantity = Decimal(value)
            if quantity <= 0 or (materials[code].unit == "pza" and quantity != quantity.to_integral_value()):
                raise ValueError(f"Cantidad incompatible con la unidad de {code}")
            lines.append(BomLine(code, quantity))
        if not lines:
            raise ValueError("Cada versión de BOM requiere al menos un material")
        versions.append(BomVersion(number, effective_on, tuple(lines)))
    if not versions or versions[0].effective_on != start_on:
        raise ValueError("Cada producto requiere una BOM inicial desde el primer día")
    return tuple(versions)


def load_catalog(path: Path = CATALOG_PATH) -> Catalog:
    raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_json_fields)
    start_on = date.fromisoformat(raw["start_on"])
    end_on = date.fromisoformat(raw["end_on"])
    # El día siguiente al cierre debe caer exactamente 24 meses después del inicio.
    if start_on.day != 1 or end_on + timedelta(days=1) != start_on.replace(year=start_on.year + 2):
        raise ValueError("El catálogo debe cubrir 24 meses calendario completos")
    version, seed = raw["version"], raw["seed"]
    if type(version) is not int or version < 1 or type(seed) is not int or seed < 0:
        raise ValueError("La versión debe ser un entero positivo y la semilla un entero no negativo")
    materials = tuple(Material(**item) for item in raw["materials"])
    validate_codes(materials, "M", 30)
    if any(item.unit not in UNITS for item in materials):
        raise ValueError("Unidad de material desconocida")
    materials_by_code = {item.code: item for item in materials}
    products = tuple(
        Product(item["code"], item["name"], item["scenario"],
                load_bom(item["bom_versions"], materials_by_code, start_on, end_on))
        for item in raw["products"]
    )
    validate_codes(products, "P", 6)
    if {product.scenario for product in products} != SCENARIOS:
        raise ValueError("El catálogo debe cubrir los seis escenarios de demanda")
    used_codes = {line.material_code for product in products
                  for bom in product.bom_versions for line in bom.lines}
    if used_codes != materials_by_code.keys():
        raise ValueError("Cada material debe aparecer en al menos una BOM")
    return Catalog(version, seed, start_on, end_on, materials, products)


if __name__ == "__main__":
    catalog = load_catalog()
    print(f"Catalogo v{catalog.version} | semilla {catalog.seed}")
    print(f"{len(catalog.products)} productos, {len(catalog.materials)} materiales")
    print(f"{catalog.start_on} a {catalog.end_on} | {len(tuple(catalog.days()))} dias")
