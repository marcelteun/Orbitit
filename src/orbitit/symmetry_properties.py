"""Geometric symmetry analysis for displayed polyhedra."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class SymmetryResult:
    """The highest detected symmetry of one geometric set."""

    name: str
    order: int
    generators: tuple[str, ...]

    def format(self, label):
        lines = [f"{label}: {self.name} (order {self.order})"]
        lines.extend(f"  {generator}" for generator in self.generators)
        return lines


def _unique_points(points, tolerance):
    """Return one representative for coincident points."""
    result = []
    for point in points:
        if not any(np.linalg.norm(point - other) <= tolerance for other in result):
            result.append(point)
    return np.array(result, dtype=float)


def _canonical_axis(axis):
    axis = axis / np.linalg.norm(axis)
    for value in axis:
        if abs(value) > 1e-8:
            if value < 0:
                axis = -axis
            break
    return axis


def _axis(matrix):
    values, vectors = np.linalg.eig(matrix)
    index = int(np.argmin(np.abs(values - 1)))
    vector = np.real(vectors[:, index])
    if np.linalg.norm(vector) < 1e-8:
        return None
    return _canonical_axis(vector)


def _negative_axis(matrix):
    values, vectors = np.linalg.eig(matrix)
    index = int(np.argmin(np.abs(values + 1)))
    vector = np.real(vectors[:, index])
    if np.linalg.norm(vector) < 1e-8:
        return None
    return _canonical_axis(vector)


def _matrix_order(matrix, tolerance):
    current = np.eye(3)
    for order in range(1, 61):
        current = current @ matrix
        if np.max(np.abs(current - np.eye(3))) <= tolerance:
            return order
    return 0


def _same_matrix(left, right, tolerance):
    return np.max(np.abs(left - right)) <= tolerance


def _find_transforms(points, tolerance):
    """Enumerate orthogonal maps that preserve a centered point set."""
    if len(points) < 1:
        return [np.eye(3)]
    if len(points) < 3:
        return [np.eye(3)]

    distances = ((points[:, None] - points[None, :]) ** 2).sum(axis=2)
    first = int(np.argmax((points * points).sum(axis=1)))
    second = int(np.argmax(np.linalg.norm(np.cross(points, points[first]), axis=1)))
    third = int(
        np.argmax(np.abs(np.dot(points, np.cross(points[first], points[second]))))
    )
    source = np.stack([points[first], points[second], points[third]], axis=1)
    if abs(np.linalg.det(source)) <= tolerance**3:
        return [np.eye(3)]

    squared_tolerance = max(tolerance * tolerance * 4, 1e-14)
    transforms = []
    norm = (points * points).sum(axis=1)
    first_candidates = np.flatnonzero(np.abs(norm - norm[first]) <= squared_tolerance)
    for target_first in first_candidates:
        second_candidates = np.flatnonzero(
            np.abs(distances[target_first] - distances[first, second])
            <= squared_tolerance
        )
        for target_second in second_candidates:
            third_candidates = np.flatnonzero(
                (np.abs(distances[target_first] - distances[first, third]) <= squared_tolerance)
                & (
                    np.abs(distances[target_second] - distances[second, third])
                    <= squared_tolerance
                )
            )
            for target_third in third_candidates:
                target = np.stack(
                    [
                        points[target_first],
                        points[target_second],
                        points[target_third],
                    ],
                    axis=1,
                )
                if abs(np.linalg.det(target)) <= tolerance**3:
                    continue
                try:
                    matrix = target @ np.linalg.inv(source)
                except np.linalg.LinAlgError:
                    continue
                if np.max(np.abs(matrix.T @ matrix - np.eye(3))) > tolerance * 10:
                    continue
                mapped = points @ matrix.T
                nearest = np.min(
                    ((mapped[:, None] - points[None]) ** 2).sum(axis=2), axis=1
                )
                if np.max(nearest) > squared_tolerance:
                    continue
                if not any(_same_matrix(matrix, old, tolerance * 10) for old in transforms):
                    transforms.append(matrix)
    return transforms or [np.eye(3)]


def _family_name(transforms, tolerance):
    direct = [matrix for matrix in transforms if np.linalg.det(matrix) > 0]
    has_inversion = any(
        _same_matrix(matrix, -np.eye(3), tolerance * 10) for matrix in transforms
    )
    rotation_orders = [
        _matrix_order(matrix, tolerance * 10)
        for matrix in direct
        if _matrix_order(matrix, tolerance * 10) > 1
    ]
    maximum = max(rotation_orders, default=1)
    direct_order = len(direct)
    if direct_order == 1:
        base = "E"
    elif direct_order == 12 and maximum == 3:
        base = "A4"
    elif direct_order == 24 and maximum == 4:
        base = "S4"
    elif direct_order == 60 and maximum == 5:
        base = "A5"
    elif len(set(rotation_orders)) == 1 and direct_order == maximum:
        base = f"C{maximum}"
    elif maximum >= 2 and direct_order == 2 * maximum:
        base = f"D{maximum}"
    else:
        base = f"order {direct_order}"

    if has_inversion:
        return "ExI" if base == "E" else f"{base}xI"
    if len(transforms) == direct_order:
        return base
    if base == "A4":
        return "S4A4"
    if base.startswith("C"):
        improper_orders = [
            _matrix_order(matrix, tolerance * 10)
            for matrix in transforms
            if np.linalg.det(matrix) < 0
        ]
        if improper_orders and all(order == 2 for order in improper_orders):
            return f"DnCn (n={maximum})"
        return f"C2nCn (n={maximum})"
    if base.startswith("D"):
        return f"D2nDn (n={maximum})"
    return base


def _format_vector(vector):
    return "(" + ", ".join(f"{value:.3g}" for value in vector) + ")"


def _generators(transforms, name, tolerance):
    direct = [
        matrix for matrix in transforms
        if np.linalg.det(matrix) > 0 and _matrix_order(matrix, tolerance * 10) > 1
    ]
    by_order = {}
    for matrix in direct:
        order = _matrix_order(matrix, tolerance * 10)
        by_order.setdefault(order, matrix)
    generators = []
    if "A5" in name:
        for order in (3, 5):
            if order in by_order:
                generators.append(
                    f"{order}-fold axis {_format_vector(_axis(by_order[order]))}"
                )
    elif "S4" in name and "A4" not in name:
        for order in (4,):
            if order in by_order:
                generators.append(
                    f"{order}-fold axis {_format_vector(_axis(by_order[order]))}"
                )
    elif by_order:
        order = max(by_order)
        generators.append(
            f"{order}-fold axis {_format_vector(_axis(by_order[order]))}"
        )
    if "xI" in name:
        generators.append("central inversion")
    elif len(transforms) > len(direct) + 1:
        reversing = next(
            matrix for matrix in transforms
            if np.linalg.det(matrix) < 0
        )
        order = _matrix_order(reversing, tolerance * 10)
        if order == 2:
            generators.append(
                f"reflection plane normal {_format_vector(_negative_axis(reversing))}"
            )
        else:
            generators.append(
                f"rotary inversion axis {_format_vector(_axis(reversing))}"
            )
    return tuple(generators) or ("identity only",)


def _result(points, tolerance):
    centered = points - points.mean(axis=0)
    centered = _unique_points(centered, tolerance)
    transforms = _find_transforms(centered, tolerance)
    name = _family_name(transforms, tolerance)
    return SymmetryResult(
        name,
        len(transforms),
        _generators(transforms, name, tolerance),
    )


def analyze_symmetry(shape, tolerance):
    """Return geometric symmetry for vertices and polygonal faces."""
    tolerance = tolerance * 10
    vertices = np.array(
        [(shape.orientation * vertex)[:] for vertex in shape.vs],
        dtype=float,
    )
    used = sorted({index for face in shape.fs for index in face})
    used_vertices = vertices[used] if used else np.empty((0, 3))
    all_result = _result(vertices, tolerance)
    used_result = _result(used_vertices, tolerance)

    face_points = [
        np.array([vertices[index] for index in face], dtype=float)
        for face in shape.fs
        if len(face) >= 3 and all(0 <= index < len(vertices) for index in face)
    ]
    if not face_points:
        face_result = SymmetryResult("E", 1, ("identity only",))
    else:
        face_result = _face_result(vertices, face_points, tolerance)
    return all_result, used_result, face_result


def _face_result(vertices, faces, tolerance):
    center = vertices.mean(axis=0)
    points = _unique_points(vertices - center, tolerance)
    transforms = _find_transforms(points, tolerance)
    keys = Counter(
        tuple(sorted(tuple(np.round((point - center) / tolerance, 1)) for point in face))
        for face in faces
    )
    preserving = []
    for matrix in transforms:
        transformed = Counter()
        for face in faces:
            transformed_face = [
                center + matrix @ (point - center) for point in face
            ]
            transformed[tuple(sorted(tuple(np.round(
                (point - center) / tolerance, 1
            )) for point in transformed_face))] += 1
        if transformed == keys:
            preserving.append(matrix)
    name = _family_name(preserving or [np.eye(3)], tolerance)
    return SymmetryResult(
        name,
        len(preserving) or 1,
        _generators(preserving or [np.eye(3)], name, tolerance),
    )
