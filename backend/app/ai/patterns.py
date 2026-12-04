"""Detección de patrones con fórmulas propias y evidencia por fecha de corte."""

from dataclasses import dataclass
from datetime import date, timedelta
from math import fsum, isfinite, sqrt

from app.ai.series import Series

TREND_DAYS = 168
SEASON_DAYS = 112
SEASON_LAGS = (7, 28)
ANOMALY_DAYS = 56
REGIME_DAYS = 28


@dataclass(frozen=True)
class PatternThresholds:
    trend_fraction: float = 0.15
    season_correlation: float = 0.60
    anomaly_score: float = 3.5
    zero_mad_fraction: float = 0.20
    regime_fraction: float = 0.30

    def __post_init__(self):
        fractions = (self.trend_fraction, self.anomaly_score, self.zero_mad_fraction, self.regime_fraction)
        if not all(isfinite(value) and value > 0 for value in fractions) or not 0 < self.season_correlation <= 1:
            raise ValueError("Los umbrales de detección son inválidos")


@dataclass(frozen=True)
class Trend:
    label: str
    slope_per_day: float | None
    relative_change: float | None
    weeks_used: int
    start_on: date
    threshold: float


@dataclass(frozen=True)
class LagEvidence:
    lag_days: int
    pair_count: int
    correlation: float | None


@dataclass(frozen=True)
class Seasonality:
    period_days: int | None
    lags: tuple[LagEvidence, ...]
    start_on: date
    threshold: float


@dataclass(frozen=True)
class Anomaly:
    label: str
    day: date
    start_on: date
    observed_quantity: float | None
    typical_quantity: float | None
    mad: float | None
    score: float | None
    threshold: float | None
    method: str
    samples: int


@dataclass(frozen=True)
class Regime:
    label: str
    start_on: date
    previous_samples: int
    recent_samples: int
    previous_median: float | None
    recent_median: float | None
    threshold: float | None


@dataclass(frozen=True)
class PatternReport:
    cutoff: date
    trend: Trend
    seasonality: Seasonality
    anomaly: Anomaly
    regime: Regime


def median(values) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def least_squares_slope(points) -> float:
    x_mean = fsum(x for x, _ in points) / len(points)
    y_mean = fsum(y for _, y in points) / len(points)
    numerator = fsum((x - x_mean) * (y - y_mean) for x, y in points)
    denominator = fsum((x - x_mean) ** 2 for x, _ in points)
    return numerator / denominator


def trend_for(values, cutoff, threshold, quantum):
    start = cutoff - timedelta(days=TREND_DAYS)
    weeks = []
    for offset in range(0, TREND_DAYS, 7):
        week = [values[day] for i in range(offset, offset + 7)
                if (day := start + timedelta(days=i)) in values]
        if len(week) >= 4:
            weeks.append((offset + 3, median(week)))
    # Exigir cobertura de las dos puntas evita extrapolar un segmento aislado.
    if len(weeks) < 16 or weeks[-1][0] - weeks[0][0] < 105:
        return Trend("insufficient_data", None, None, len(weeks), start, threshold)
    slope = least_squares_slope(weeks)
    level = median(y for _, y in weeks)
    relative = slope * (weeks[-1][0] - weeks[0][0]) / max(abs(level), quantum)
    label = "rising" if relative > threshold else "falling" if relative < -threshold else "stable"
    return Trend(label, slope, relative, len(weeks), start, threshold)


def correlation(pairs) -> float | None:
    left_mean = fsum(left for left, _ in pairs) / len(pairs)
    right_mean = fsum(right for _, right in pairs) / len(pairs)
    left_variation = fsum((left - left_mean) ** 2 for left, _ in pairs)
    right_variation = fsum((right - right_mean) ** 2 for _, right in pairs)
    if left_variation == 0 or right_variation == 0:
        return None
    covariance = fsum((left - left_mean) * (right - right_mean) for left, right in pairs)
    return max(-1.0, min(1.0, covariance / sqrt(left_variation * right_variation)))


def seasonality_for(values, cutoff, slope, threshold):
    start = cutoff - timedelta(days=SEASON_DAYS)
    detrended = {day: value - slope * (day - start).days for day, value in values.items() if day >= start}
    results = []
    for lag in SEASON_LAGS:
        pairs = [(detrended[previous], value) for day, value in detrended.items()
                 if (previous := day - timedelta(days=lag)) in detrended]
        results.append(LagEvidence(lag, len(pairs), correlation(pairs) if len(pairs) >= 28 else None))
    # Priorizamos el menor período respaldado. Una señal a 28 días puede repetir la semanal.
    period = next((result.lag_days for result in results
                   if result.correlation is not None and result.correlation >= threshold), None)
    return Seasonality(period, tuple(results), start, threshold)


def anomaly_for(values, cutoff, thresholds, quantum):
    target = cutoff - timedelta(days=1)
    start = target - timedelta(days=ANOMALY_DAYS)
    value = values.get(target)
    # Comparamos lunes con lunes, y así sucesivamente, para reducir falsos picos semanales.
    reference = [quantity for day, quantity in values.items()
                 if start <= day < target and day.weekday() == target.weekday()]
    if value is None or len(reference) < 5:
        return Anomaly("insufficient_data", target, start, value, None, None, None, None,
                       "unavailable", len(reference))
    typical = median(reference)
    mad = median(abs(quantity - typical) for quantity in reference)
    difference = value - typical
    if mad > 0:
        score = 0.67448975 * difference / mad
        threshold, method = thresholds.anomaly_score, "mad"
    else:
        score = difference
        threshold, method = max(2 * quantum, thresholds.zero_mad_fraction * abs(typical)), "absolute_zero_mad"
    label = "high" if score > threshold else "low" if score < -threshold else "normal"
    return Anomaly(label, target, start, value, typical, mad, score, threshold, method, len(reference))


def regime_for(values, cutoff, fraction, quantum):
    middle = cutoff - timedelta(days=REGIME_DAYS)
    start = middle - timedelta(days=REGIME_DAYS)
    previous = [value for day, value in values.items() if start <= day < middle]
    recent = [value for day, value in values.items() if day >= middle]
    if min(len(previous), len(recent)) < 14:
        return Regime("insufficient_data", start, len(previous), len(recent), None, None, None)
    old, new = median(previous), median(recent)
    spread = max(median(abs(value - old) for value in previous), median(abs(value - new) for value in recent))
    threshold = max(2 * quantum, fraction * abs(old), 3 * spread)
    difference = new - old
    label = "possible_increase" if difference > threshold else "possible_decrease" if difference < -threshold else "stable"
    return Regime(label, start, len(previous), len(recent), old, new, threshold)


def detect_patterns(series: Series, cutoff: date, thresholds: PatternThresholds = PatternThresholds()) -> PatternReport:
    """Evalúa solo observaciones completas disponibles en ese corte."""
    values = {day: float(value) for day, value in
              series.observed_before(cutoff, window_days=max(TREND_DAYS, SEASON_DAYS)).items()}
    quantum = 1.0 if series.unit == "pza" else 0.001
    trend = trend_for(values, cutoff, thresholds.trend_fraction, quantum)
    return PatternReport(
        cutoff,
        trend,
        seasonality_for(values, cutoff, trend.slope_per_day or 0.0, thresholds.season_correlation),
        anomaly_for(values, cutoff, thresholds, quantum),
        regime_for(values, cutoff, thresholds.regime_fraction, quantum),
    )
