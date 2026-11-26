"""Validación de valores numéricos compartida por los modelos propios."""

from math import isfinite
from typing import Iterable


def finite_values(values: Iterable[float]) -> tuple[float, ...]:
    converted = tuple(float(value) for value in values)
    if not all(isfinite(value) for value in converted):
        raise ValueError("Todos los valores deben ser números finitos")
    return converted
