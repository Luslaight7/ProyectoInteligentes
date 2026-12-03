"""Reentrenamiento con observaciones revisadas y una validación posterior al ajuste."""

from dataclasses import asdict
from datetime import date, timedelta
from hashlib import sha256
from math import fsum, isfinite
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.ai.evaluation import BASELINES, HORIZONS, METHODS, forecast_candidates, measure, select_method
from app.ai.forecasting import FEATURE_VERSION, fit_candidate, predict_days, training_rows
from app.ai.registry import REGISTRY_VERSION, canonical, compatible_release, series_folder
from app.ai.series import Series

VALIDATION_ORIGINS = 3
VALIDATION_LOOKBACK_WEEKS = 13


def write_once(path: Path, record: dict) -> bool:
    """Publica un archivo íntegro sin reemplazar una versión ya disponible."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
            temporary = Path(temp.name)
            temp.write(canonical(record) + b"\n")
            temp.flush()
            os.fsync(temp.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            return False
        return True
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def previous_cutoff(folder: Path, series: Series, cutoff: date) -> date | None:
    for path in sorted(folder.glob("????-??-??.json"), reverse=True):
        try:
            day = date.fromisoformat(path.stem)
            if day <= cutoff:
                compatible_release(path, series)
                return day
        except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
            continue
    return None


def compare(series: Series, cutoff: date):
    observed = series.observed_before(cutoff)
    latest = cutoff - timedelta(days=max(HORIZONS))
    origins = []
    for week in range(VALIDATION_LOOKBACK_WEEKS):
        origin = latest - timedelta(weeks=week)
        targets = [origin + timedelta(days=h - 1) for h in HORIZONS]
        if all(day in observed for day in targets):
            origins.append((origin, targets))
            if len(origins) == VALIDATION_ORIGINS:
                break
    if len(origins) != VALIDATION_ORIGINS:
        return None

    evaluations = [(origin, targets, forecast_candidates(series, origin))
                   for origin, targets in reversed(origins)]
    validation = {}
    holdout = {}
    for method in METHODS:
        scored = []
        for _, targets, forecasts in evaluations:
            vector = forecasts[method]
            scored.append({horizon: (float(observed[day]), vector[horizon - 1])
                           for horizon, day in zip(HORIZONS, targets, strict=True)
                           if vector is not None and vector[horizon - 1] is not None})
        validation[method] = {h: measure(row[h] for row in scored[:-1] if h in row) for h in HORIZONS}
        holdout[method] = {h: measure([scored[-1][h]] if h in scored[-1] else []) for h in HORIZONS}
    candidate = select_method(validation, VALIDATION_ORIGINS - 1)
    if candidate is None:
        return None
    return candidate, validation, holdout, [origin.isoformat() for origin, _, _ in evaluations]


def train_series(series: Series, cutoff: date, registry: Path) -> str:
    folder = series_folder(registry, series)
    previous = previous_cutoff(folder, series, cutoff)
    if previous == cutoff:
        return "version_conservada"
    if previous is not None and not any(row.quality == "observed" and previous < row.available_on <= cutoff
                                       and row.day < cutoff for row in series.observations):
        return "sin_datos_nuevos"
    comparison = compare(series, cutoff)
    if comparison is None:
        return "historial_insuficiente"
    candidate, validation, holdout, origins = comparison
    if candidate in BASELINES:
        return "referencia_preferida"
    reference_errors = [fsum(holdout[method][h].mae for h in HORIZONS)
                        for method in BASELINES if all(holdout[method][h].samples for h in HORIZONS)]
    if (not reference_errors or not all(holdout[candidate][h].samples for h in HORIZONS)
            or fsum(holdout[candidate][h].mae for h in HORIZONS) >= min(reference_errors)):
        return "validacion_no_superada"
    method, strategy = candidate.split("/")
    try:
        rows, labels = training_rows(series, cutoff, strategy)
        model = fit_candidate(rows, labels, method)
        predictions = predict_days(model, series, cutoff, max(HORIZONS), strategy)
        if predictions is None or not all(isfinite(value) and value >= 0 for value in predictions):
            return "ajuste_fallido"
    except (ArithmeticError, ValueError):
        return "ajuste_fallido"

    observed = series.observed_before(cutoff)
    evidence = {key: {name: {str(h): asdict(cell) for h, cell in cells.items()} for name, cells in values.items()}
                for key, values in (("validation", validation), ("holdout", holdout))}
    payload = {
        "registry_version": REGISTRY_VERSION, "feature_version": FEATURE_VERSION,
        "kind": series.kind, "code": series.code, "unit": series.unit,
        "series_start": min(row.day for row in series.observations).isoformat(), "training_cutoff": cutoff.isoformat(),
        "history_sha256": sha256(canonical({day.isoformat(): str(amount) for day, amount in observed.items()})).hexdigest(),
        "evaluation_sha256": sha256(canonical({"origins": origins, **evidence})).hexdigest(),
        "candidate": candidate, "validation": evidence["validation"][candidate],
        "weekly_evaluation": {"origins": origins, **evidence}, "training_rows": len(rows), "artifact": model.to_dict(),
    }
    record = {"model_version": sha256(canonical(payload)).hexdigest(), "payload": payload}
    written = write_once(folder / f"{cutoff.isoformat()}.json", record)
    return candidate if written else "version_conservada"
