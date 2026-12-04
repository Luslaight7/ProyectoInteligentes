"""Regresión lineal múltiple y descenso del gradiente en Python estándar."""

from dataclasses import dataclass
from math import fsum, isfinite, sqrt
from typing import Iterable, Sequence

from app.ai.models.numeric import finite_values

ARTIFACT_VERSION = 1


def mse_and_gradients(matrix: Sequence[Sequence[float]], targets: Sequence[float],
                      weights: Sequence[float], intercept: float) -> tuple[float, tuple[float, ...], float]:
    """Calcula el error y sus derivadas para una matriz ya validada y normalizada."""
    errors = tuple(fsum(value * weight for value, weight in zip(row, weights, strict=True))
                   + intercept - target for row, target in zip(matrix, targets, strict=True))
    count = len(errors)
    loss = fsum(error * error for error in errors) / count
    # Derivar el cuadrado da 2*error. Para cada peso también se multiplica por su variable.
    gradient = tuple(2 * fsum(row[column] * error for row, error in zip(matrix, errors, strict=True)) / count
                     for column in range(len(weights)))
    return loss, gradient, 2 * fsum(errors) / count


@dataclass(frozen=True)
class GradientRegression:
    means: tuple[float, ...]
    scales: tuple[float, ...]
    weights: tuple[float, ...]
    intercept: float

    def predict_raw(self, rows: Iterable[Iterable[float]]) -> tuple[float, ...]:
        predictions = []
        for row in rows:
            values = finite_values(row)
            if len(values) != len(self.weights):
                raise ValueError("La fila de predicción tiene un número incorrecto de variables")
            result = self.intercept + fsum(
                weight * ((value - mean) / scale)
                for value, mean, scale, weight in zip(values, self.means, self.scales, self.weights, strict=True)
            )
            if not isfinite(result):
                raise ValueError("La predicción supera el rango numérico")
            predictions.append(result)
        return tuple(predictions)

    def predict(self, rows: Iterable[Iterable[float]]) -> tuple[float, ...]:
        """Pronóstico de demanda. La salida se limita inferiormente a cero."""
        return tuple(max(0.0, value) for value in self.predict_raw(rows))

    def to_dict(self) -> dict:
        return {
            "version": ARTIFACT_VERSION, "method": "gradient_regression",
            "means": list(self.means), "scales": list(self.scales),
            "weights": list(self.weights), "intercept": self.intercept,
        }

    @classmethod
    def from_dict(cls, artifact: dict) -> "GradientRegression":
        if artifact["version"] != ARTIFACT_VERSION or artifact["method"] != "gradient_regression":
            raise ValueError("Versión o método de regresión incompatible")
        means = finite_values(artifact["means"])
        scales = finite_values(artifact["scales"])
        weights = finite_values(artifact["weights"])
        intercept, = finite_values((artifact["intercept"],))
        if not weights or len(means) != len(weights) or len(scales) != len(weights) or min(scales) <= 0:
            raise ValueError("Parámetros de regresión incompatibles")
        return cls(means, scales, weights, intercept)


@dataclass(frozen=True)
class FitResult:
    model: GradientRegression
    loss_history: tuple[float, ...]
    converged: bool


def fit(rows: Iterable[Iterable[float]], targets: Iterable[float], *,
        learning_rate: float = 0.05, max_epochs: int = 1200, tolerance: float = 1e-7) -> FitResult:
    learning_rate, tolerance = finite_values((learning_rate, tolerance))
    if learning_rate <= 0 or tolerance < 0 or type(max_epochs) is not int or max_epochs < 1:
        raise ValueError("Tasa, tolerancia o número de épocas inválidos")

    raw = tuple(finite_values(row) for row in rows)
    labels = finite_values(targets)
    if len(raw) < 2 or len(raw) != len(labels) or not raw[0]:
        raise ValueError("Se requieren al menos dos filas de entrenamiento y sus etiquetas")
    width = len(raw[0])
    if any(len(row) != width for row in raw):
        raise ValueError("Todas las filas deben tener las mismas variables")

    # Las estadísticas se calculan una vez y solo a partir de las filas de entrenamiento.
    means = tuple(fsum(row[column] for row in raw) / len(raw) for column in range(width))
    scales = tuple(sqrt(fsum((row[column] - mean) ** 2 for row in raw) / len(raw)) or 1.0
                   for column, mean in enumerate(means))
    matrix = tuple(tuple((value - mean) / scale for value, mean, scale in zip(row, means, scales, strict=True))
                   for row in raw)
    weights, intercept = (0.0,) * width, 0.0
    history = []
    converged = False

    for epoch in range(max_epochs + 1):
        loss, gradient, grad_intercept = mse_and_gradients(matrix, labels, weights, intercept)
        if not all(isfinite(value) for value in (loss, *gradient, grad_intercept)):
            raise ValueError("El entrenamiento divergió. Revisa la escala y la tasa de aprendizaje")
        if history and loss > history[-1] + max(1e-14, history[-1] * 1e-12):
            raise ValueError("La pérdida aumentó durante el entrenamiento. Reduce la tasa de aprendizaje")
        history.append(loss)
        converged = max(abs(grad_intercept), *(abs(value) for value in gradient)) <= tolerance
        if converged or epoch == max_epochs:
            break
        weights = tuple(weight - learning_rate * step for weight, step in zip(weights, gradient, strict=True))
        intercept -= learning_rate * grad_intercept

    return FitResult(GradientRegression(means, scales, weights, intercept), tuple(history), converged)
