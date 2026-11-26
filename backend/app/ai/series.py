"""Carga observaciones de entrenamiento y controla su disponibilidad temporal."""

import csv
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
from typing import Literal

Quality = Literal["observed", "missing", "censored"]
SeriesKind = Literal["product", "direct"]
FILES = {
    "product": "model_inputs/product_observations.csv",
    "direct": "model_inputs/direct_observations.csv",
}
OBSERVATION_FIELDS = ["day", "series_code", "unit", "observed_quantity", "quality", "available_on"]


@dataclass(frozen=True)
class Observation:
    day: date
    quantity: Decimal | None
    quality: Quality
    available_on: date


@dataclass(frozen=True)
class Series:
    kind: SeriesKind
    code: str
    unit: str
    observations: tuple[Observation, ...]

    def observed_before(self, cutoff: date, *, window_days: int | None = None) -> dict[date, Decimal]:
        """Usa solo mediciones completas disponibles al comenzar el día de corte."""
        earliest = cutoff - timedelta(days=window_days) if window_days is not None else date.min
        return {row.day: row.quantity for row in self.observations
                if earliest <= row.day < cutoff and row.available_on <= cutoff
                and row.quality == "observed" and row.quantity is not None}


@dataclass(frozen=True)
class Period:
    start_on: date
    end_on: date


@dataclass(frozen=True)
class History:
    train: Period
    validation: Period
    test: Period
    series: tuple[Series, ...]

    def get_series(self, kind: SeriesKind, code: str) -> Series:
        for item in self.series:
            if item.kind == kind and item.code == code:
                return item
        raise ValueError(f"Serie desconocida: {kind}/{code}")


def read_input(root: Path, manifest: dict, kind: SeriesKind, start: date, end: date) -> tuple[Series, ...]:
    filename = FILES[kind]
    payload = (root / filename).read_bytes()
    entry = manifest["files"][filename]
    if sha256(payload).hexdigest() != entry["sha256"]:
        raise ValueError(f"Archivo de observaciones modificado: {filename}")
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8")))
    if reader.fieldnames != OBSERVATION_FIELDS:
        raise ValueError(f"Columnas inesperadas en {filename}")
    by_series: dict[str, dict[date, Observation]] = {}
    units = {}
    for row in reader:
        code, unit, quality = row["series_code"], row["unit"], row["quality"]
        day, available = date.fromisoformat(row["day"]), date.fromisoformat(row["available_on"])
        if not code or unit not in ("pza", "m", "kg") or (kind == "product" and unit != "pza"):
            raise ValueError(f"Código o unidad incompatible en {filename}")
        if units.setdefault(code, unit) != unit:
            raise ValueError(f"La unidad de {code} cambia en el historial")
        observations = by_series.setdefault(code, {})
        if not start <= day <= end or available <= day or day in observations:
            raise ValueError(f"Fecha inválida o repetida en {code}: {day}")
        value = row["observed_quantity"]
        if quality not in ("observed", "missing", "censored") or (quality == "missing") != (value == ""):
            raise ValueError(f"Calidad incompatible con la cantidad de {code}: {day}")
        quantity = Decimal(value) if value else None
        if quantity is not None:
            precision = Decimal("1") if unit == "pza" else Decimal("0.001")
            if not quantity.is_finite() or quantity < 0 or quantity != quantity.quantize(precision):
                raise ValueError(f"Cantidad inválida de {code}: {day}")
        observations[day] = Observation(day, quantity, quality, available)
    expected_days = (end - start).days + 1
    if not by_series or any(len(rows) != expected_days for rows in by_series.values()):
        raise ValueError(f"Calendario incompleto en {filename}")
    if sum(map(len, by_series.values())) != entry["rows"]:
        raise ValueError(f"Número de registros incompatible con el manifiesto: {filename}")
    return tuple(Series(kind, code, units[code], tuple(rows[day] for day in sorted(rows)))
                 for code, rows in sorted(by_series.items()))


def load_history(root: Path) -> History:
    """Lee el manifiesto y los CSV observados. Las etiquetas de simulación viven aparte."""
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest["export_version"] != 1:
        raise ValueError("Versión de exportación no admitida")
    start = date.fromisoformat(manifest["start_on"])
    end = date.fromisoformat(manifest["end_on"])
    train, validation, test = [
        Period(date.fromisoformat(manifest["periods"][key]["start_on"]),
               date.fromisoformat(manifest["periods"][key]["end_on"]))
        for key in ("train", "validation", "test")
    ]
    if (any(period.end_on < period.start_on for period in (train, validation, test))
        or train.start_on != start or test.end_on != end
        or train.end_on + timedelta(days=1) != validation.start_on
        or validation.end_on + timedelta(days=1) != test.start_on):
        raise ValueError("Las particiones deben ser cronológicas y cubrir todo el historial sin solaparse")
    series = read_input(root, manifest, "product", start, end) + read_input(root, manifest, "direct", start, end)
    return History(train, validation, test, series)
