"""Árbol binario de regresión con cortes por suma de cuadrados del error."""

from dataclasses import dataclass
from math import fsum
from typing import Iterable, Sequence

from app.ai.models.numeric import finite_values

ARTIFACT_VERSION = 1
MAX_DEPTH = 32


@dataclass(frozen=True)
class Node:
    prediction: float
    sample_count: int
    sse: float
    feature_index: int | None = None
    threshold: float | None = None
    left: "Node | None" = None
    right: "Node | None" = None

    def to_dict(self) -> dict:
        info = {"prediction": self.prediction, "sample_count": self.sample_count, "sse": self.sse}
        if self.feature_index is not None:
            info.update(feature_index=self.feature_index, threshold=self.threshold,
                        left=self.left.to_dict(), right=self.right.to_dict())
        return info


@dataclass(frozen=True)
class RegressionTree:
    feature_count: int
    root: Node

    def predict_raw(self, rows: Iterable[Iterable[float]]) -> tuple[float, ...]:
        result = []
        for row in rows:
            values = finite_values(row)
            if len(values) != self.feature_count:
                raise ValueError("La fila de predicción tiene un número incorrecto de variables")
            node = self.root
            while node.feature_index is not None:
                node = node.left if values[node.feature_index] <= node.threshold else node.right
            result.append(node.prediction)
        return tuple(result)

    def predict(self, rows: Iterable[Iterable[float]]) -> tuple[float, ...]:
        return tuple(max(0.0, value) for value in self.predict_raw(rows))

    def to_dict(self) -> dict:
        return {"version": ARTIFACT_VERSION, "method": "regression_tree",
                "feature_count": self.feature_count, "root": self.root.to_dict()}

    @classmethod
    def from_dict(cls, artifact: dict) -> "RegressionTree":
        width = artifact["feature_count"]
        if (artifact["version"] != ARTIFACT_VERSION or artifact["method"] != "regression_tree"
                or type(width) is not int or width < 1):
            raise ValueError("Versión o configuración incompatible con el árbol")
        return cls(width, read_node(artifact["root"], width, depth=0))


def read_node(artifact: dict, width: int, depth: int) -> Node:
    base = {"prediction", "sample_count", "sse"}
    split_fields = {"feature_index", "threshold", "left", "right"}
    if depth > MAX_DEPTH or set(artifact) not in (base, base | split_fields):
        raise ValueError("Estructura de nodo incompatible")
    prediction, sse = finite_values((artifact["prediction"], artifact["sse"]))
    count = artifact["sample_count"]
    if type(count) is not int or count < 1 or sse < 0:
        raise ValueError("Estadísticas de nodo inválidas")
    if set(artifact) == base:
        return Node(prediction, count, sse)
    feature = artifact["feature_index"]
    if type(feature) is not int or not 0 <= feature < width:
        raise ValueError("Variable de corte desconocida")
    threshold, = finite_values((artifact["threshold"],))
    left = read_node(artifact["left"], width, depth + 1)
    right = read_node(artifact["right"], width, depth + 1)
    if left.sample_count + right.sample_count != count:
        raise ValueError("Número de muestras incompatible con las ramas")
    return Node(prediction, count, sse, feature, threshold, left, right)


@dataclass(frozen=True)
class Split:
    feature_index: int
    threshold: float
    loss: float
    left: tuple[int, ...]
    right: tuple[int, ...]


def prefix_sse(values: Iterable[float]) -> tuple[float, ...]:
    """SSE acumulado respecto de la media de cada prefijo."""
    count, mean, sse = 0, 0.0, 0.0
    result = []
    for value in values:
        count += 1
        delta = value - mean
        mean += delta / count
        # Al actualizar la media, el incremento exacto del SSE es delta × (valor − nueva media).
        sse += delta * (value - mean)
        result.append(max(0.0, sse))
    return tuple(result)


def find_split(matrix: Sequence[Sequence[float]], targets: Sequence[float],
               indexes: tuple[int, ...], min_samples_leaf: int) -> Split | None:
    best = None
    count = len(indexes)
    for column in range(len(matrix[0])):
        ordered = sorted(indexes, key=lambda index: matrix[index][column])
        values = [targets[index] for index in ordered]
        left_sse = prefix_sse(values)
        right_sse = prefix_sse(reversed(values))
        for cut in range(min_samples_leaf, count - min_samples_leaf + 1):
            lower, upper = matrix[ordered[cut - 1]][column], matrix[ordered[cut]][column]
            if lower == upper:
                continue
            loss = left_sse[cut - 1] + right_sse[count - cut - 1]
            if best is None or loss < best[0]:
                # Si no hay punto medio representable, el límite inferior conserva la partición.
                midpoint = lower / 2 + upper / 2
                threshold = midpoint if lower <= midpoint < upper else lower
                best = loss, column, threshold, ordered, cut
    if best is None:
        return None
    loss, column, threshold, ordered, cut = best
    return Split(column, threshold, loss, tuple(ordered[:cut]), tuple(ordered[cut:]))


def fit(rows: Iterable[Iterable[float]], targets: Iterable[float], *,
        max_depth: int = 5, min_samples_split: int = 16,
        min_samples_leaf: int = 8, min_gain: float = 1e-9) -> RegressionTree:
    min_gain, = finite_values((min_gain,))
    if (type(max_depth) is not int or not 0 <= max_depth <= MAX_DEPTH
            or type(min_samples_split) is not int or min_samples_split < 2
            or type(min_samples_leaf) is not int or min_samples_leaf < 1 or min_gain < 0):
        raise ValueError("Parámetros de profundidad, muestras o ganancia inválidos")
    matrix = tuple(finite_values(row) for row in rows)
    labels = finite_values(targets)
    if len(matrix) < 2 or len(matrix) != len(labels) or not matrix[0]:
        raise ValueError("Se requieren al menos dos filas de entrenamiento y sus etiquetas")
    width = len(matrix[0])
    if any(len(row) != width for row in matrix):
        raise ValueError("Todas las filas deben tener las mismas variables")

    def build(indexes, depth):
        count = len(indexes)
        average = fsum(labels[index] for index in indexes) / count
        sse = fsum((labels[index] - average) ** 2 for index in indexes)
        leaf = Node(average, count, sse)
        if depth == max_depth or count < max(min_samples_split, 2 * min_samples_leaf) or sse <= min_gain:
            return leaf
        split = find_split(matrix, labels, indexes, min_samples_leaf)
        if split is None or sse - split.loss <= min_gain:
            return leaf
        return Node(average, count, sse, split.feature_index, split.threshold,
                    build(split.left, depth + 1), build(split.right, depth + 1))

    return RegressionTree(width, build(tuple(range(len(matrix))), 0))
