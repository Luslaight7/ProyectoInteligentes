"""Demanda verdadera de la simulación, previa a cualquier restricción de stock."""

import argparse
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256

from simulations.catalog import Catalog, Material, Product, load_catalog

GENERATOR_VERSION = 1
WEEKDAY_ADJUSTMENT = (2, 2, 1, 1, 0, -2, -3)
SEASONAL_ADJUSTMENT = (-3, -3, -2, 0, 2, 5, 7, 7, 4, 1, -1, -3)
SPIKE_OFFSETS = {95, 332, 578, 688}

# Probabilidad diaria expresada sobre siete y cantidad en pasos de la unidad base.
# Los materiales ausentes tienen cero demanda directa en este escenario ficticio.
DIRECT_PROFILES = {
    "M04": (2, 1, 4, Decimal("0.250")),
    "M07": (3, 1, 8, Decimal("0.500")),
    "M08": (4, 1, 8, Decimal("0.500")),
    "M09": (2, 1, 4, Decimal("0.250")),
    "M10": (1, 1, 6, Decimal("0.125")),
    "M11": (3, 1, 10, Decimal("1")),
    "M16": (2, 1, 5, Decimal("1")),
    "M25": (3, 1, 8, Decimal("1")),
    "M27": (6, 2, 12, Decimal("1")),
    "M30": (2, 1, 4, Decimal("1")),
}


@dataclass(frozen=True)
class ProductDemand:
    day: date
    product_code: str
    requested_quantity: int
    injected_spike: bool


@dataclass(frozen=True)
class DirectDemand:
    day: date
    material_code: str
    unit: str
    requested_quantity: Decimal


@dataclass(frozen=True)
class DemandHistory:
    generator_version: int
    catalog_version: int
    seed: int
    products: tuple[ProductDemand, ...]
    direct_materials: tuple[DirectDemand, ...]


def draw(seed: int, stream: str, code: str, day: date, limit: int) -> int:
    # Cada fecha y serie tiene su propio valor. El resultado no depende del orden de generación.
    key = f"{GENERATOR_VERSION}:{seed}:{stream}:{code}:{day.isoformat()}".encode("ascii")
    return int.from_bytes(sha256(key).digest()[:8], "big") % limit


def product_demand(product: Product, day: date, start_on: date, seed: int) -> ProductDemand:
    offset = (day - start_on).days
    noise = draw(seed, "product-noise", product.code, day, 5) - 2
    weekly = WEEKDAY_ADJUSTMENT[day.weekday()]
    spike = False
    match product.scenario:
        case "stable":
            units = 11 + weekly + noise
        case "growth":
            units = 7 + offset // 36 + weekly + noise
        case "decline":
            units = 28 - offset // 38 + weekly + noise
        case "seasonal":
            units = 10 + SEASONAL_ADJUSTMENT[day.month - 1] + weekly + noise
        case "spikes":
            spike = offset in SPIKE_OFFSETS
            units = 8 + weekly + noise + (25 if spike else 0)
        case "intermittent":
            occurs = draw(seed, "intermittent", product.code, day, 7) < 2
            units = 3 + noise if occurs else 0
        case _:
            raise ValueError(f"Escenario desconocido para {product.code}")
    return ProductDemand(day, product.code, units, spike)


def direct_demand(material: Material, day: date, seed: int) -> DirectDemand:
    profile = DIRECT_PROFILES.get(material.code)
    quantity = Decimal(0)
    if profile:
        frequency, minimum, maximum, step = profile
        if draw(seed, "direct-occurrence", material.code, day, 7) < frequency:
            ticks = minimum + draw(seed, "direct-quantity", material.code, day, maximum - minimum + 1)
            quantity = ticks * step
    return DirectDemand(day, material.code, material.unit, quantity)


def generate_demand(catalog: Catalog, *, seed: int | None = None) -> DemandHistory:
    seed = catalog.seed if seed is None else seed
    if type(seed) is not int or seed < 0:
        raise ValueError("La semilla debe ser un entero no negativo")
    days = tuple(catalog.days())
    products_by_code = sorted(catalog.products, key=lambda item: item.code)
    materials_by_code = sorted(catalog.materials, key=lambda item: item.code)
    products = tuple(product_demand(product, day, catalog.start_on, seed)
                     for day in days for product in products_by_code)
    direct = tuple(direct_demand(material, day, seed)
                   for day in days for material in materials_by_code)
    return DemandHistory(GENERATOR_VERSION, catalog.version, seed, products, direct)


def main():
    parser = argparse.ArgumentParser(description="Genera demanda ficticia y muestra un resumen.")
    parser.add_argument("--seed", type=int, help="Semilla alternativa para repetir otro escenario")
    args = parser.parse_args()
    if args.seed is not None and args.seed < 0:
        parser.error("la semilla debe ser un entero no negativo")
    result = generate_demand(load_catalog(), seed=args.seed)
    print(f"Generador v{result.generator_version} | catalogo v{result.catalog_version} | semilla {result.seed}")
    print(f"{result.products[0].day} a {result.products[-1].day}")
    print(f"{len(result.products)} registros diarios de productos")
    print(f"{len(result.direct_materials)} registros diarios de demanda directa")
    print(f"{sum(row.injected_spike for row in result.products)} picos de demanda programados")


if __name__ == "__main__":
    main()
