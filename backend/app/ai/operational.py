"""Ensayo de inventario fuera de muestra con entregas comunes entre métodos."""

import argparse
from collections import defaultdict
import csv
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import io
import json
from pathlib import Path

from app.ai.evaluation import METHODS, forecast_candidates, read_truth, rolling_cutoffs
from app.ai.forecasting import FEATURE_VERSION
from app.ai.registry import validate_selection
from app.ai.series import load_history

ZERO = Decimal(0)
TEST_DAYS = 30
# Supuesto exclusivo de este ensayo. El pedido hipotético llega al final del día 7.
ARRIVAL_INDEX = 6


@dataclass(frozen=True)
class InventoryResult:
    hypothetical_order: Decimal
    shortage: Decimal
    shortage_days: int
    closing_stock: Decimal


def replay(opening, estimated, actual, recorded_receipts, *, quantum, arrival_index=ARRIVAL_INDEX):
    if not estimated or not len(estimated) == len(actual) == len(recorded_receipts):
        raise ValueError("Las series de suministro y demanda deben cubrir las mismas fechas")
    if not 0 <= arrival_index < len(actual):
        raise ValueError("La entrega hipotética debe caer dentro del ensayo")
    if any(not value.is_finite() or value < 0 for value in (opening, *estimated, *actual, *recorded_receipts)):
        raise ValueError("El ensayo requiere cantidades no negativas y finitas")
    # El pedido solo mira el stock del corte y la demanda pronosticada.
    # Las recepciones reales posteriores se reproducen como hechos del ensayo.
    order = max(ZERO, sum(estimated) - opening).quantize(quantum, rounding=ROUND_CEILING)
    stock, shortage, shortage_days = opening, ZERO, 0
    for offset, (demand, receipt) in enumerate(zip(actual, recorded_receipts, strict=True)):
        fulfilled = min(demand, stock)
        missing = demand - fulfilled
        shortage += missing
        shortage_days += int(missing > 0)
        stock = stock - fulfilled + receipt
        if offset == arrival_index:
            stock += order
    return InventoryResult(order, shortage, shortage_days, stock)


def material_demand(catalog, day, quantities):
    totals = defaultdict(Decimal)
    for product in catalog["products"]:
        quantity = quantities["product", product["code"]]
        bom = next(version for version in reversed(product["bom_versions"])
                   if date.fromisoformat(version["effective_on"]) <= day)
        for code, amount in bom["lines"].items():
            totals[code] += quantity * Decimal(amount)
    for material in catalog["materials"]:
        code = material["code"]
        totals[code] += quantities["direct", code]
    return totals


def compare(root: Path, report_path: Path) -> dict:
    history = load_history(root)
    manifest_bytes = (root / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    report = json.loads(report_path.read_bytes())
    if (report["report_version"] != 2 or report["feature_version"] != FEATURE_VERSION
            or report["history_sha256"] != sha256(manifest_bytes).hexdigest()):
        raise ValueError("El informe de selección no corresponde al historial")
    validation_cuts = [day.isoformat() for day in rolling_cutoffs(history.validation)]
    if report["validation_cutoffs"] != validation_cuts:
        raise ValueError("El informe tiene cortes de validación incompatibles")
    cut = history.test.start_on
    last = cut + timedelta(days=TEST_DAYS - 1)
    if last > history.test.end_on:
        raise ValueError("La prueba final no cubre los 30 días del ensayo")

    def read(name):
        payload = (root / name).read_bytes()
        if sha256(payload).hexdigest() != manifest["files"][name]["sha256"]:
            raise ValueError(f"Archivo de ensayo modificado: {name}")
        return payload

    def rows(name):
        return csv.DictReader(io.StringIO(read(name).decode("utf-8")))

    catalog = json.loads(read("catalog.json"))
    opening = {row["material_code"]: Decimal(row["opening_quantity"])
               for row in rows("operations/material_days.csv") if row["day"] == cut.isoformat()}
    orders = {row["reference"]: row["material_code"] for row in rows("operations/orders.csv")}
    receipts = defaultdict(Decimal)
    for row in rows("operations/receipts.csv"):
        day = date.fromisoformat(row["received_on"])
        if cut <= day <= last:
            receipts[day, orders[row["order_reference"]]] += Decimal(row["quantity"])

    selection = {}
    for row in report["series"]:
        key = row["kind"], row["code"]
        if key in selection:
            raise ValueError("Serie repetida en el informe")
        selection[key] = validate_selection(row, len(validation_cuts))[0]
    forecasts = {(series.kind, series.code): forecast_candidates(series, cut) for series in history.series}
    if selection.keys() != forecasts.keys() or any(method is None for method in selection.values()):
        raise ValueError("Se requiere una selección validada para todas las series")
    truth = read_truth(root)
    dates = tuple(cut + timedelta(days=i) for i in range(TEST_DAYS))
    actual = [material_demand(catalog, day, {
        key: Decimal(str(truth[key[0]][key[1], day])) for key in forecasts
    }) for day in dates]
    results, unavailable = {}, []
    for method in (*METHODS, "selected_by_series"):
        vectors = {key: candidates[selection[key] if method == "selected_by_series" else method]
                   for key, candidates in forecasts.items()}
        if any(vector is None or any(value is None for value in vector[:TEST_DAYS]) for vector in vectors.values()):
            unavailable.append(method)
            continue
        projected = [material_demand(catalog, cut, {key: Decimal(str(vector[offset]))
                     for key, vector in vectors.items()}) for offset in range(TEST_DAYS)]
        results[method] = {}
        for item in catalog["materials"]:
            code, unit = item["code"], item["unit"]
            result = replay(opening[code], tuple(day[code] for day in projected),
                            tuple(day[code] for day in actual), tuple(receipts[day, code] for day in dates),
                            quantum=Decimal("1") if unit == "pza" else Decimal("0.001"))
            results[method][code] = {"unit": unit, **asdict(result)}
    return {"start_on": cut, "end_on": last, "hypothetical_arrival": dates[ARRIVAL_INDEX],
            "results": results, "unavailable_methods": unavailable}


def main():
    parser = argparse.ArgumentParser(description="Compara el efecto de los pronósticos en un ensayo de inventario.")
    parser.add_argument("history", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = compare(args.history, args.report)
        content = json.dumps(result, default=str, allow_nan=False, indent=2) + "\n"
        with args.output.open("x", encoding="utf-8") as output:
            output.write(content)
        for method, materials in result["results"].items():
            example = materials["M27"]
            print(f"{method}: M27 faltante {example['shortage']} | saldo final {example['closing_stock']}")
    except (OSError, ValueError, KeyError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
