"""Versiones de pronóstico y respaldo local de demanda."""

import argparse
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re

from app.ai.baselines import MAX_HORIZON, forecast_baseline
from app.ai.evaluation import BASELINES, HORIZONS, METHODS, Metrics, rolling_cutoffs, select_method
from app.ai.forecasting import FEATURE_VERSION, fit_candidate, predict_days, training_rows
from app.ai.models.gradient_regression import GradientRegression
from app.ai.models.regression_tree import RegressionTree
from app.ai.series import Series, load_history

REGISTRY_VERSION = 1
MODEL_READERS = {
    "gradient_regression": GradientRegression.from_dict,
    "regression_tree": RegressionTree.from_dict,
}


@dataclass(frozen=True)
class ForecastDay:
    forecast_date: date
    series_id: str
    unit: str
    horizon_days: int
    predicted_qty: float | None
    method: str | None
    model_version: str | None
    training_cutoff: date | None
    forecast_cutoff: date
    quality_status: str


def canonical(data: dict) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def series_folder(root: Path, series: Series) -> Path:
    if series.kind not in ("product", "direct") or not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,39}", series.code):
        raise ValueError("Identificador de serie incompatible")
    return root / series.kind / series.code


def validate_selection(row: dict, samples: int) -> tuple[str | None, dict]:
    validation = {}
    for method in METHODS:
        validation[method] = {}
        for horizon in HORIZONS:
            cell = Metrics(**row["validation"][method][str(horizon)])
            if (type(cell.samples) is not int or not 0 <= cell.samples <= samples
                    or (cell.samples == 0 and cell.mae is not None)
                    or (cell.samples > 0 and (cell.mae is None or not isfinite(cell.mae) or cell.mae < 0))):
                raise ValueError("Métricas de validación inválidas")
            validation[method][horizon] = cell
    method = select_method(validation, samples)
    if row["selected_on_validation"] != method:
        raise ValueError("El método registrado no coincide con el ganador de validación")
    evidence = {str(h): asdict(validation[method][h]) for h in HORIZONS} if method else {}
    return method, evidence


def publish(root: Path, report_file: Path, registry: Path) -> dict[str, str]:
    history = load_history(root)
    history_digest = sha256((root / "manifest.json").read_bytes()).hexdigest()
    report_bytes = report_file.read_bytes()
    report_digest = sha256(report_bytes).hexdigest()
    report = json.loads(report_bytes)
    cutoffs = [cutoff.isoformat() for cutoff in rolling_cutoffs(history.validation)]
    if (report["report_version"] != 2 or report["feature_version"] != FEATURE_VERSION
            or report["history_sha256"] != history_digest or report["validation_cutoffs"] != cutoffs or not cutoffs):
        raise ValueError("El informe no corresponde al historial o a los cortes de validación")

    training_cutoff = history.test.end_on + timedelta(days=1)
    pending = {}
    for row in report["series"]:
        series = history.get_series(row["kind"], row["code"])
        key = f"{series.kind}/{series.code}"
        if key in pending or row["unit"] != series.unit:
            raise ValueError(f"Serie incompatible o duplicada en la evaluación: {key}")
        candidate, evidence = validate_selection(row, len(cutoffs))
        pending[key] = series, candidate, evidence

    results = {}
    for key, (series, candidate, evidence) in pending.items():
        if candidate is None:
            results[key] = "sin_candidato_valido"
            continue
        artifact = None
        sample_count = 0
        if candidate not in BASELINES:
            method, strategy = candidate.split("/")
            try:
                rows, targets = training_rows(series, training_cutoff, strategy)
                sample_count = len(rows)
                model = fit_candidate(rows, targets, method)
                predictions = predict_days(model, series, training_cutoff, MAX_HORIZON, strategy)
                if predictions is None or not all(isfinite(value) and value >= 0 for value in predictions):
                    raise ValueError("El modelo no produce un pronóstico válido")
                artifact = model.to_dict()
            except (ArithmeticError, ValueError):
                results[key] = "ajuste_fallido"
                continue
        payload = {
            "registry_version": REGISTRY_VERSION, "feature_version": FEATURE_VERSION,
            "kind": series.kind, "code": series.code, "unit": series.unit,
            "series_start": min(row.day for row in series.observations).isoformat(),
            "training_cutoff": training_cutoff.isoformat(),
            "history_sha256": history_digest, "evaluation_sha256": report_digest,
            "candidate": candidate, "validation": evidence, "training_rows": sample_count,
            "artifact": artifact,
        }
        model_version = sha256(canonical(payload)).hexdigest()
        folder = series_folder(registry, series)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{training_cutoff.isoformat()}.json"
        content = canonical({"model_version": model_version, "payload": payload}) + b"\n"
        try:
            with path.open("xb") as output:
                output.write(content)
        except FileExistsError:
            if path.read_bytes() != content:
                results[key] = "version_del_mismo_corte_preservada"
                continue
        results[key] = candidate
    return results


def compatible_release(path: Path, series: Series) -> tuple[dict, str]:
    record = json.loads(path.read_text(encoding="utf-8"))
    payload = record["payload"]
    version = record["model_version"]
    if (sha256(canonical(payload)).hexdigest() != version
            or payload["registry_version"] != REGISTRY_VERSION or payload["feature_version"] != FEATURE_VERSION
            or (payload["kind"], payload["code"], payload["unit"]) != (series.kind, series.code, series.unit)
            or not series.observations
            or payload["series_start"] != min(row.day for row in series.observations).isoformat()
            or payload["training_cutoff"] != path.stem or payload["candidate"] not in METHODS):
        raise ValueError("Versión de pronóstico incompatible")
    return payload, version


def forecast(series: Series, cutoff: date, horizon: int, registry: Path) -> tuple[ForecastDay, ...]:
    if type(horizon) is not int or not 1 <= horizon <= MAX_HORIZON:
        raise ValueError("El horizonte debe estar entre 1 y 90 días")
    folder = series_folder(registry, series)
    paths = sorted((path for path in folder.glob("*.json")
                    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem) and path.stem <= cutoff.isoformat()),
                   reverse=True)
    baseline_preference = None

    def points(quantities, method, version, trained_on, status):
        return tuple(ForecastDay(cutoff + timedelta(days=offset), f"{series.kind}/{series.code}",
                                series.unit, offset + 1, quantity, method, version, trained_on, cutoff, status)
                     for offset, quantity in enumerate(quantities))

    for index, path in enumerate(paths):
        try:
            payload, version = compatible_release(path, series)
            candidate = payload["candidate"]
            if candidate in BASELINES:
                baseline_preference = baseline_preference or candidate
                continue
            method, strategy = candidate.split("/")
            model = MODEL_READERS[method](payload["artifact"])
            predictions = predict_days(model, series, cutoff, horizon, strategy)
            if predictions is not None and all(isfinite(value) and value >= 0 for value in predictions):
                status = "validated_model" if index == 0 else "previous_validated_model"
                return points(predictions, candidate, version, date.fromisoformat(path.stem), status)
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
            continue

    for method in dict.fromkeys((baseline_preference or "moving_average", "moving_average", "naive")):
        predictions = forecast_baseline(series, cutoff, horizon, method)
        quantity = predictions[0].predicted_quantity
        if quantity is not None:
            return points((float(quantity),) * horizon, method, None, None, "baseline")
    return points((None,) * horizon, None, None, None, "unavailable")


def main():
    parser = argparse.ArgumentParser(description="Registra versiones y emite pronósticos de demanda.")
    actions = parser.add_subparsers(dest="action", required=True)
    activate = actions.add_parser("publish")
    activate.add_argument("history", type=Path)
    activate.add_argument("report", type=Path)
    activate.add_argument("registry", type=Path)
    predict = actions.add_parser("forecast")
    predict.add_argument("history", type=Path)
    predict.add_argument("registry", type=Path)
    predict.add_argument("--series", required=True, help="Ejemplo: product/P01")
    predict.add_argument("--cutoff", required=True, type=date.fromisoformat)
    predict.add_argument("--horizon", type=int, default=7)
    args = parser.parse_args()
    try:
        if args.action == "publish":
            results = publish(args.history, args.report, args.registry)
            print(json.dumps(results, indent=2, sort_keys=True))
        else:
            series = load_history(args.history).get_series(*args.series.split("/", 1))
            print(json.dumps([asdict(point) for point in forecast(series, args.cutoff, args.horizon, args.registry)],
                             indent=2, default=date.isoformat, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
