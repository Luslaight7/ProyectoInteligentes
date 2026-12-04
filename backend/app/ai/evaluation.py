"""Compara modelos en ventanas cronológicas y separa selección de prueba final."""

import argparse
import csv
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from hashlib import sha256
import io
import json
from math import fsum, isfinite
from pathlib import Path

from app.ai.baselines import forecast_baseline
from app.ai.forecasting import FEATURE_VERSION, fit_candidate, predict_days, training_rows
from app.ai.series import Period, Series, load_history

HORIZONS = (7, 30, 60, 90)
MODEL_METHODS = ("gradient_regression", "regression_tree")
STRATEGIES = ("recursive", "direct")
BASELINES = ("naive", "moving_average")
METHODS = BASELINES + tuple(f"{model}/{strategy}" for model in MODEL_METHODS for strategy in STRATEGIES)
TRUTH_FILES = {"product": "truth/product_demand.csv", "direct": "truth/direct_demand.csv"}


@dataclass(frozen=True)
class Metrics:
    samples: int
    mae: float | None
    wape: float | None
    bias: float | None


def measure(pairs) -> Metrics:
    """WAPE es una proporción y queda indefinida si toda la verdad es cero."""
    errors, actuals = [], []
    for actual, predicted in pairs:
        if not all(isfinite(value) and value >= 0 for value in (actual, predicted)):
            raise ValueError("Se requieren cantidades no negativas y finitas")
        actuals.append(actual)
        errors.append(predicted - actual)
    count = len(errors)
    if not count:
        return Metrics(0, None, None, None)
    absolute_sum = fsum(abs(error) for error in errors)
    total = fsum(actuals)
    return Metrics(count, absolute_sum / count, absolute_sum / total if total > 0 else None,
                   fsum(errors) / count)


def rolling_cutoffs(period: Period, horizon: int = max(HORIZONS)) -> tuple[date, ...]:
    """Inicios de mes con el horizonte completo dentro de la partición."""
    cutoffs = []
    current = period.start_on
    while current + timedelta(days=horizon - 1) <= period.end_on:
        cutoffs.append(current)
        month = current.month
        current = date(current.year + (month == 12), month % 12 + 1, 1)
    return tuple(cutoffs)


def forecast_candidates(series: Series, cutoff: date) -> dict:
    output = {}
    for method in BASELINES:
        output[method] = tuple(float(row.predicted_quantity) if row.predicted_quantity is not None else None
                               for row in forecast_baseline(series, cutoff, max(HORIZONS), method))
    for strategy in STRATEGIES:
        rows, labels = training_rows(series, cutoff, strategy)
        for method in MODEL_METHODS:
            key = f"{method}/{strategy}"
            try:
                model = fit_candidate(rows, labels, method)
                output[key] = predict_days(model, series, cutoff, max(HORIZONS), strategy)
            except (ArithmeticError, ValueError):
                output[key] = None
    return output


def read_truth(root: Path) -> dict:
    """La verdad simulada se utiliza únicamente al puntuar las predicciones."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    truth = {}
    for kind, name in TRUTH_FILES.items():
        payload = (root / name).read_bytes()
        metadata = manifest["files"][name]
        if sha256(payload).hexdigest() != metadata["sha256"]:
            raise ValueError(f"Archivo de evaluación modificado: {name}")
        code_column = "product_code" if kind == "product" else "material_code"
        values = {}
        for row in csv.DictReader(io.StringIO(payload.decode("utf-8"))):
            key = row[code_column], date.fromisoformat(row["day"])
            actual = float(row["requested_quantity"])
            if key in values or not isfinite(actual) or actual < 0:
                raise ValueError(f"Registro de verdad inválido: {name} {key}")
            values[key] = actual
        if len(values) != metadata["rows"]:
            raise ValueError(f"Número de registros inesperado: {name}")
        truth[kind] = values
    return truth


def score_series(series: Series, predictions: dict, truth: dict) -> dict[str, dict[int, Metrics]]:
    results = {}
    for method in METHODS:
        by_horizon = {}
        for horizon in HORIZONS:
            pairs = []
            for cutoff, forecasts in predictions.items():
                day = cutoff + timedelta(days=horizon - 1)
                vector = forecasts[method]
                if vector is not None and vector[horizon - 1] is not None:
                    pairs.append((truth[series.code, day], vector[horizon - 1]))
            by_horizon[horizon] = measure(pairs)
        results[method] = by_horizon
    return results


def select_method(metrics: dict, expected_samples: int) -> str | None:
    if expected_samples == 0:
        return None
    eligible = [method for method in METHODS if all(metrics[method][horizon].samples == expected_samples
                                                    for horizon in HORIZONS)]
    return min(eligible, key=lambda method: fsum(metrics[method][h].mae for h in HORIZONS), default=None)


def evaluate(root: Path, selectors=()) -> dict:
    history = load_history(root)
    selected_series = ([history.get_series(*code.split("/", 1)) for code in selectors] if selectors else history.series)
    validation_cuts = rolling_cutoffs(history.validation)
    test_cuts = rolling_cutoffs(history.test)
    if not validation_cuts or not test_cuts:
        raise ValueError("Se requieren particiones con al menos un horizonte completo")
    truth = read_truth(root)
    rows = []
    for series in selected_series:
        actuals = truth[series.kind]
        validation = score_series(series, {cut: forecast_candidates(series, cut) for cut in validation_cuts}, actuals)
        chosen = select_method(validation, len(validation_cuts))
        test = score_series(series, {cut: forecast_candidates(series, cut) for cut in test_cuts}, actuals)
        rows.append({"kind": series.kind, "code": series.code, "unit": series.unit,
                     "selected_on_validation": chosen, "validation": validation, "test": test})
    return {"report_version": 2, "feature_version": FEATURE_VERSION,
            "history_sha256": sha256((root / "manifest.json").read_bytes()).hexdigest(),
            "validation_cutoffs": validation_cuts, "test_cutoffs": test_cuts, "series": rows}


def json_default(value):
    return value.isoformat() if isinstance(value, date) else asdict(value)


def main():
    parser = argparse.ArgumentParser(description="Ejecuta la evaluación cronológica de la IA propia.")
    parser.add_argument("history", type=Path)
    parser.add_argument("--series", nargs="+", help="Series como product/P01 o direct/M27")
    parser.add_argument("--output", type=Path, help="Archivo JSON nuevo para las métricas completas")
    args = parser.parse_args()
    try:
        if args.series and any(item.count("/") != 1 for item in args.series):
            raise ValueError("Usa clase/código para cada serie")
        report = evaluate(args.history, args.series)
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(json.dumps(report, default=json_default, indent=2, allow_nan=False) + "\n")
        for row in report["series"]:
            chosen = row["selected_on_validation"]
            metric = row["test"][chosen][90].mae if chosen else None
            value = "sin dato" if metric is None else f"{metric:.3f} {row['unit']}"
            print(f"{row['kind']}/{row['code']}: {chosen or 'sin pronostico confiable'} | MAE dia 90: {value}")
    except (OSError, ValueError, KeyError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
