"""Observaciones operativas revisadas, separadas de la verdad de simulación."""

import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re

from app.ai.series import Observation, Series

FIELDS = ["kind", "series_code", "unit", "day", "available_on", "quality", "observed_quantity"]
CODE = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,39}")


def read_reviewed_history(path: Path, cutoff: date) -> tuple[Series, ...]:
    grouped = {}
    units = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != FIELDS:
            raise ValueError("Columnas inesperadas en el historial revisado")
        for number, row in enumerate(reader, 2):
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError("registro incompleto")
                kind, code, unit = row["kind"], row["series_code"], row["unit"]
                day, available = date.fromisoformat(row["day"]), date.fromisoformat(row["available_on"])
                quality, raw = row["quality"], row["observed_quantity"]
                if kind not in ("product", "direct") or not CODE.fullmatch(code):
                    raise ValueError("serie inválida")
                if unit not in ("pza", "m", "kg") or kind == "product" and unit != "pza":
                    raise ValueError("unidad inválida")
                if available <= day or quality not in ("observed", "censored", "missing"):
                    raise ValueError("fecha o calidad inválida")
                if (quality == "observed") != bool(raw):
                    raise ValueError("solo los días observados llevan cantidad")
                amount = Decimal(raw) if raw else None
                if amount is not None:
                    quantum = Decimal("1" if unit == "pza" else "0.001")
                    if not amount.is_finite() or not 0 <= amount <= Decimal("999999999999.999"):
                        raise ValueError("cantidad fuera de rango")
                    if amount != amount.quantize(quantum):
                        raise ValueError("precisión incompatible con la unidad")
                if day >= cutoff or available > cutoff:
                    continue
                key = kind, code
                days = grouped.setdefault(key, {})
                if units.setdefault(key, unit) != unit or day in days:
                    raise ValueError("unidad cambiante o día duplicado")
                days[day] = Observation(day, amount, quality, available)
            except (ValueError, InvalidOperation) as error:
                raise ValueError(f"Registro inválido en la fila {number}") from error
    return tuple(Series(kind, code, units[kind, code], tuple(days[day] for day in sorted(days)))
                 for (kind, code), days in sorted(grouped.items()))
