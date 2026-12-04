"""Entrenamiento y pronóstico multidiario de los dos modelos propios."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from app.ai.features import LAG_DAYS, WINDOW_DAYS
from app.ai.models import gradient_regression, regression_tree
from app.ai.series import Series

ModelMethod = Literal["gradient_regression", "regression_tree"]
Strategy = Literal["recursive", "direct"]
FEATURE_VERSION = 1
DIRECT_HORIZONS = (1, 7, 14, 30, 60, 90)
MIN_TRAIN_ROWS = 60
MIN_WINDOW_OBSERVATIONS = 7
LOOKBACK = 28


def feature_vector(day, known, origin, *, target=None):
    """Genera una fila usando solo valores anteriores al día de origen."""
    daily_values = [known.get(day - timedelta(days=lag)) for lag in range(1, LOOKBACK + 1)]
    observed = [value for value in daily_values if value is not None]
    if len(observed) < MIN_WINDOW_OBSERVATIONS:
        return None
    average = sum(observed) / len(observed)
    lags = tuple(daily_values[lag - 1] if daily_values[lag - 1] is not None else average for lag in LAG_DAYS)
    means = []
    for window in WINDOW_DAYS:
        subset = [value for value in daily_values[:window] if value is not None]
        means.append(sum(subset) / len(subset) if subset else average)
    calendar = target if target is not None else day
    row = (*lags, *means, calendar.weekday(), int(calendar.weekday() >= 5), calendar.month,
           (calendar - origin).days)
    return row if target is None else (*row, (target - day).days + 1)


def training_rows(series: Series, cutoff: date, strategy: Strategy) -> tuple[tuple, tuple]:
    if strategy not in ("recursive", "direct"):
        raise ValueError("Estrategia de pronóstico desconocida")
    labels = series.observed_before(cutoff)
    if not labels:
        return (), ()
    origin = min(row.day for row in series.observations)
    rows, targets = [], []
    anchors = sorted(labels) if strategy == "recursive" else [
        origin + timedelta(days=offset) for offset in range(0, (cutoff - origin).days, 3)
    ]
    for day in anchors:
        known = series.observed_before(day, window_days=LOOKBACK)
        if strategy == "recursive":
            vector = feature_vector(day, known, origin)
            if vector is not None:
                rows.append(vector)
                targets.append(labels[day])
        else:
            for horizon in DIRECT_HORIZONS:
                target = day + timedelta(days=horizon - 1)
                if target not in labels:
                    continue
                vector = feature_vector(day, known, origin, target=target)
                if vector is not None:
                    rows.append(vector)
                    targets.append(labels[target])
    return tuple(rows), tuple(targets)


def fit_candidate(rows, targets, method: ModelMethod):
    if len(rows) < MIN_TRAIN_ROWS:
        return None
    if method == "gradient_regression":
        return gradient_regression.fit(rows, targets, learning_rate=0.04, max_epochs=160).model
    if method == "regression_tree":
        return regression_tree.fit(rows, targets)
    raise ValueError("Modelo de pronóstico desconocido")


def predict_days(model, series: Series, cutoff: date, horizon: int, strategy: Strategy) -> tuple[float, ...] | None:
    if type(horizon) is not int or not 1 <= horizon <= 90:
        raise ValueError("El horizonte debe estar entre 1 y 90 días")
    if strategy not in ("recursive", "direct"):
        raise ValueError("Estrategia de pronóstico desconocida")
    if model is None or not series.observations:
        return None
    known = series.observed_before(cutoff, window_days=LOOKBACK)
    if not known:
        return None
    origin = min(row.day for row in series.observations if row.day < cutoff)
    predictions = []
    for offset in range(horizon):
        day = cutoff + timedelta(days=offset)
        if strategy == "recursive":
            row = feature_vector(day, known, origin)
        else:
            row = feature_vector(cutoff, known, origin, target=day)
        if row is None:
            return None
        prediction, = model.predict((row,))
        predictions.append(prediction)
        if strategy == "recursive":
            # Los rezagos futuros solo pueden provenir de predicciones anteriores.
            known[day] = Decimal(str(prediction))
    return tuple(predictions)
