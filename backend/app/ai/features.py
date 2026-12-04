"""Variables históricas que se calculan respecto de un corte explícito."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.ai.series import Series

LAG_DAYS = (1, 7, 14, 28)
WINDOW_DAYS = (7, 28)


@dataclass(frozen=True)
class HistoricalFeatures:
    day: date
    weekday: int
    month: int
    lags: tuple[Decimal | None, ...]
    moving_means: tuple[Decimal | None, ...]
    observed_counts: tuple[int, ...]


def build_features(series: Series, day: date) -> HistoricalFeatures:
    values = series.observed_before(day, window_days=max(max(LAG_DAYS), max(WINDOW_DAYS)))
    lags = tuple(values.get(day - timedelta(days=lag)) for lag in LAG_DAYS)
    means, counts = [], []
    for days in WINDOW_DAYS:
        recent = [value for when, value in values.items() if when >= day - timedelta(days=days)]
        means.append(sum(recent, Decimal(0)) / len(recent) if recent else None)
        counts.append(len(recent))
    return HistoricalFeatures(day, day.weekday(), day.month, lags, tuple(means), tuple(counts))
