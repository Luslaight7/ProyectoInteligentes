"""Exporta un paquete reproducible con datos observados y verdad separados."""

import argparse
import csv
from dataclasses import asdict, fields
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from simulations.catalog import CATALOG_PATH, load_catalog
from simulations.operations import simulate
from simulations.quality import Observation, build_observations, temporal_periods

EXPORT_VERSION = 1
DEFAULT_ROOT = Path(__file__).with_name("generated")
PRODUCT_OBSERVATIONS = "model_inputs/product_observations.csv"
DIRECT_OBSERVATIONS = "model_inputs/direct_observations.csv"
CSV_NAMES = {
    PRODUCT_OBSERVATIONS, DIRECT_OBSERVATIONS, "truth/product_demand.csv", "truth/direct_demand.csv",
    "truth/product_service.csv", "operations/plans.csv", "operations/material_days.csv",
    "operations/movements.csv", "operations/orders.csv", "operations/receipts.csv",
}


def file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def write_csv(path: Path, rows: tuple) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(field.name for field in fields(rows[0]))
        for row in rows:
            writer.writerow(asdict(row).values())
    return len(rows)


def export_history(output: Path, *, seed: int | None = None) -> dict:
    catalog = load_catalog()
    history = simulate(catalog, seed=seed)
    products, direct = build_observations(catalog, history)
    tables = {
        PRODUCT_OBSERVATIONS: products,
        DIRECT_OBSERVATIONS: direct,
        "truth/product_demand.csv": history.demand.products,
        "truth/direct_demand.csv": history.demand.direct_materials,
        "truth/product_service.csv": history.product_service,
        "operations/plans.csv": history.plans,
        "operations/material_days.csv": history.material_days,
        "operations/movements.csv": history.movements,
        "operations/orders.csv": history.orders,
        "operations/receipts.csv": history.receipts,
    }
    # Cada ejecución usa un destino nuevo. El manifiesto se publica después de los datos.
    output.mkdir(parents=True, exist_ok=False)
    (output / "catalog.json").write_bytes(CATALOG_PATH.read_bytes())
    files = {"catalog.json": {"sha256": file_hash(output / "catalog.json")}}
    for name, rows in tables.items():
        path = output / name
        files[name] = {"rows": write_csv(path, rows), "sha256": file_hash(path)}
    manifest = {
        "export_version": EXPORT_VERSION,
        "catalog_version": catalog.version,
        "demand_version": history.demand.generator_version,
        "operations_version": history.version,
        "seed": history.demand.seed,
        "start_on": catalog.start_on,
        "end_on": catalog.end_on,
        "periods": {key: asdict(period) for key, period in temporal_periods(catalog).items()},
        "files": files,
    }
    (output / "manifest.json").write_bytes(
        (json.dumps(manifest, default=date.isoformat, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return validate_export(output)


def validate_observations(path, days, series) -> dict[str, int]:
    expected = {(day, code) for day in days for code in series}
    seen = set()
    quality_counts = {"missing": 0, "observed": 0, "censored": 0}
    with path.open(encoding="utf-8", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != [field.name for field in fields(Observation)]:
            raise ValueError(f"Columnas incorrectas en {path.name}")
        for row in reader:
            day = date.fromisoformat(row["day"])
            code = row["series_code"]
            key = day, code
            if key not in expected or key in seen or row["unit"] != series[code]:
                raise ValueError(f"Fecha, serie o unidad inválida en {path.name}: {key}")
            if date.fromisoformat(row["available_on"]) != day + timedelta(days=1):
                raise ValueError(f"Fecha de disponibilidad inválida en {path.name}: {key}")
            quality, value = row["quality"], row["observed_quantity"]
            if quality not in quality_counts or (quality == "missing") != (value == ""):
                raise ValueError(f"Observación incompatible con su calidad en {path.name}: {key}")
            if value:
                quantity = Decimal(value)
                if not quantity.is_finite() or quantity < 0:
                    raise ValueError(f"Cantidad inválida en {path.name}: {key}")
                decimals = 0 if row["unit"] == "pza" else 3
                if quantity != quantity.quantize(Decimal(1).scaleb(-decimals)):
                    raise ValueError(f"Precisión incompatible con la unidad en {path.name}: {key}")
            seen.add(key)
            quality_counts[quality] += 1
    if seen != expected:
        raise ValueError(f"Faltan días o series en {path.name}")
    return quality_counts


def validate_export(output: Path) -> dict:
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if manifest["export_version"] != EXPORT_VERSION or manifest["files"].keys() != CSV_NAMES | {"catalog.json"}:
        raise ValueError("Versión o archivos del manifiesto incompatibles")
    for name, metadata in manifest["files"].items():
        path = output / name
        if not path.is_file() or file_hash(path) != metadata["sha256"]:
            raise ValueError(f"Archivo faltante o modificado: {name}")
        if name in CSV_NAMES:
            with path.open(encoding="utf-8", newline="") as source:
                reader = csv.reader(source)
                next(reader, None)
                if sum(1 for _ in reader) != metadata["rows"]:
                    raise ValueError(f"Cantidad de filas incorrecta: {name}")
    catalog = load_catalog(output / "catalog.json")
    expected_periods = {
        key: {"start_on": period.start_on.isoformat(), "end_on": period.end_on.isoformat()}
        for key, period in temporal_periods(catalog).items()
    }
    if (manifest["start_on"], manifest["end_on"], manifest["catalog_version"], manifest["periods"]) != (
        catalog.start_on.isoformat(), catalog.end_on.isoformat(), catalog.version, expected_periods
    ):
        raise ValueError("El calendario o las particiones no coinciden con el catálogo")
    days = tuple(catalog.days())
    validate_observations(output / PRODUCT_OBSERVATIONS, days, {p.code: "pza" for p in catalog.products})
    validate_observations(output / DIRECT_OBSERVATIONS, days, {m.code: m.unit for m in catalog.materials})
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Exporta o valida los archivos del historial simulado.")
    actions = parser.add_subparsers(dest="action", required=True)
    generate = actions.add_parser("generate")
    generate.add_argument("--output", type=Path)
    generate.add_argument("--seed", type=int)
    verify = actions.add_parser("verify")
    verify.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "generate":
            seed = load_catalog().seed if args.seed is None else args.seed
            output = args.output or DEFAULT_ROOT / f"historial-v{EXPORT_VERSION}-semilla-{seed}"
            manifest = export_history(output, seed=seed)
        else:
            output = args.output
            manifest = validate_export(output)
    except FileExistsError:
        parser.error(f"{output} ya existe. Elige otra carpeta o usa verify.")
    except (OSError, ValueError, ArithmeticError, KeyError) as error:
        parser.error(str(error))
    print(f"Paquete validado: {output}")
    print(f"{len(manifest['files'])} archivos de datos | semilla {manifest['seed']}")
    print(f"{manifest['start_on']} a {manifest['end_on']}")


if __name__ == "__main__":
    main()
