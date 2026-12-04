"""Dos pronósticos tradicionales escritos directamente en Python."""

import argparse
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from app.ai.series import Series, load_history

Method = Literal["naive", "moving_average"]
MAX_HORIZON = 90
DEFAULT_WINDOW = 28
MIN_FOR_AVERAGE = 7


@dataclass(frozen=True)
class Forecast:
    forecast_date: date
    horizon_days: int
    predicted_quantity: Decimal | None
    method: Method
    cutoff: date
    observations_used: int


def forecast_baseline(series: Series, cutoff: date, horizon: int, method: Method, *,
                      window_days: int = DEFAULT_WINDOW, min_for_average: int = MIN_FOR_AVERAGE) -> tuple[Forecast, ...]:
    if type(horizon) is not int or not 1 <= horizon <= MAX_HORIZON:
        raise ValueError("El horizonte debe estar entre 1 y 90 días")
    if type(window_days) is not int or type(min_for_average) is not int or not 1 <= min_for_average <= window_days:
        raise ValueError("La ventana y el mínimo de observaciones son incompatibles")
    values = series.observed_before(cutoff, window_days=window_days)
    prediction = None
    samples = 0
    if method == "naive":
        if values:
            prediction, samples = values[max(values)], 1
    elif method == "moving_average":
        samples = len(values)
        if samples >= min_for_average:
            prediction = sum(values.values(), Decimal(0)) / samples
    else:
        raise ValueError(f"Método desconocido: {method}")
    # Ambos métodos sostienen el mismo nivel. El primer día pronosticado es el día del corte.
    return tuple(Forecast(cutoff + timedelta(days=offset), offset + 1,
                          prediction, method, cutoff, samples) for offset in range(horizon))


def main():
    parser = argparse.ArgumentParser(description="Calcula referencias para una serie histórica.")
    parser.add_argument("history", type=Path)
    parser.add_argument("--kind", choices=("product", "direct"), default="product")
    parser.add_argument("--code", default="P01")
    parser.add_argument("--horizon", type=int, default=7)
    args = parser.parse_args()
    try:
        history = load_history(args.history)
        series = history.get_series(args.kind, args.code)
        cutoff = history.validation.start_on
        print(f"{series.code} | Corte {cutoff} | Horizonte {args.horizon} dias")
        for method in ("naive", "moving_average"):
            first = forecast_baseline(series, cutoff, args.horizon, method)[0]
            value = "sin pronostico confiable" if first.predicted_quantity is None else f"{first.predicted_quantity:.3f} {series.unit}/dia"
            print(f"{method}: {value} ({first.observations_used} observaciones)")
    except (OSError, ValueError, KeyError, ArithmeticError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
