"""Geometric symmetry analysis for displayed polyhedra."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math

import numpy as np

from orbitit import geomtypes, isometry


@dataclass(frozen=True)
class SymmetryResult:
    """The highest detected symmetry of one geometric set."""

    name: str
    order: int
    generators: tuple[str, ...]
    alignment: object = None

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


def _find_planar_transforms(points, tolerance):
    """Enumerate orthogonal maps preserving a point set in one plane."""
    _, singular_values, basis_vectors = np.linalg.svd(points, full_matrices=False)
    if singular_values[1] <= tolerance:
        return [np.eye(3)]
    basis = basis_vectors[:2].T
    normal = np.cross(basis[:, 0], basis[:, 1])
    coordinates = points @ basis
    distances = ((coordinates[:, None] - coordinates[None, :]) ** 2).sum(axis=2)
    first = int(np.argmax((coordinates * coordinates).sum(axis=1)))
    second = int(
        np.argmax(
            np.abs(
                coordinates[:, 0] * coordinates[first, 1]
                - coordinates[:, 1] * coordinates[first, 0]
            )
        )
    )
    source = np.stack([coordinates[first], coordinates[second]], axis=1)
    if abs(np.linalg.det(source)) <= tolerance:
        return [np.eye(3)]

    squared_tolerance = max(tolerance * tolerance * 4, 1e-14)
    transforms = []
    norm = (coordinates * coordinates).sum(axis=1)
    first_candidates = np.flatnonzero(
        np.abs(norm - norm[first]) <= squared_tolerance
    )
    for target_first in first_candidates:
        second_candidates = np.flatnonzero(
            np.abs(distances[target_first] - distances[first, second])
            <= squared_tolerance
        )
        for target_second in second_candidates:
            target = np.stack(
                [
                    coordinates[target_first],
                    coordinates[target_second],
                ],
                axis=1,
            )
            try:
                matrix_2d = target @ np.linalg.inv(source)
            except np.linalg.LinAlgError:
                continue
            if np.max(np.abs(matrix_2d.T @ matrix_2d - np.eye(2))) > tolerance * 10:
                continue
            mapped = coordinates @ matrix_2d.T
            nearest = np.min(
                ((mapped[:, None] - coordinates[None]) ** 2).sum(axis=2),
                axis=1,
            )
            if np.max(nearest) > squared_tolerance:
                continue
            matrix = basis @ matrix_2d @ basis.T + np.outer(normal, normal)
            if not any(_same_matrix(matrix, old, tolerance * 10) for old in transforms):
                transforms.append(matrix)
    return transforms or [np.eye(3)]


def _unique_axes(axes, tolerance):
    result = []
    for axis in axes:
        if not any(np.max(np.abs(axis - other)) <= tolerance for other in result):
            result.append(axis)
    return result


def _find_transforms(points, tolerance):
    """Enumerate orthogonal maps that preserve a centered point set."""
    if len(points) < 1:
        return [np.eye(3)]
    if len(points) < 3:
        return [np.eye(3)]
    _, singular_values, _ = np.linalg.svd(points, full_matrices=False)
    if singular_values[2] <= tolerance * 10:
        return _find_planar_transforms(points, tolerance)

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
            return f"D{maximum}C{maximum}"
        return f"C{2 * maximum}C{maximum}"
    if base.startswith("D"):
        return f"D{2 * maximum}D{maximum}"
    return base


def _format_vector(vector):
    return "(" + ", ".join(f"{value:.3g}" for value in vector) + ")"


def _frame(first, second):
    first = first / np.linalg.norm(first)
    second = second - first * np.dot(first, second)
    second = second / np.linalg.norm(second)
    return np.column_stack((first, second, np.cross(first, second)))


def _best_alignment(candidates, tolerance):
    candidates = [
        matrix for matrix in candidates
        if np.linalg.det(matrix) > 0
    ]
    if not candidates:
        return None
    result = min(
        candidates,
        key=lambda matrix: abs(math.atan2(
            np.linalg.norm([matrix[2, 1] - matrix[1, 2],
                            matrix[0, 2] - matrix[2, 0],
                            matrix[1, 0] - matrix[0, 1]]),
            np.trace(matrix) - 1,
        )),
    )
    if np.max(np.abs(result - np.eye(3))) <= tolerance * 10:
        return None
    return result


def _standard_group_matrices(name):
    group = isometry.A5xI() if "xI" in name else isometry.A5()
    return [np.array(transform.matrix(), dtype=float) for transform in group]


def _group_alignment(candidates, transforms, name, tolerance):
    standard = _standard_group_matrices(name)
    standard_keys = {
        tuple(np.round(matrix, 7).ravel())
        for matrix in standard
    }
    matching = []
    for candidate in candidates:
        if all(
            tuple(np.round(candidate @ transform @ candidate.T, 7).ravel())
            in standard_keys
            for transform in transforms
        ):
            matching.append(candidate)
    return _best_alignment(matching, tolerance)


def _alignment_matrix(transforms, name, tolerance):
    direct = [
        matrix for matrix in transforms
        if np.linalg.det(matrix) > 0
    ]
    axes = {}
    for matrix in direct:
        order = _matrix_order(matrix, tolerance * 10)
        if order > 1:
            axis = _axis(matrix)
            if axis is not None:
                axes.setdefault(order, []).append(axis)
    axes = {
        order: _unique_axes(order_axes, tolerance * 10)
        for order, order_axes in axes.items()
    }

    if "A5" in name:
        if 3 not in axes or 5 not in axes:
            return None
        phi = (1 + math.sqrt(5)) / 2
        target = _frame(
            np.array([1.0, 1.0, 1.0]),
            np.array([0.0, phi, 1.0]),
        )
        target_dot = abs(np.dot(
            np.array([1.0, 1.0, 1.0]) / math.sqrt(3),
            np.array([0.0, phi, 1.0]) / math.sqrt(phi * phi + 1),
        ))
        candidates = [
            target @ _frame(source_three * source_three_sign,
                            source_five * source_five_sign).T
            for source_three in axes[3]
            for source_five in axes[5]
            for source_three_sign in (-1, 1)
            for source_five_sign in (-1, 1)
            if abs(
                abs(np.dot(source_three, source_five))
                - target_dot
            ) <= 1e-3
        ]
        return _group_alignment(candidates, transforms, name, tolerance)
    elif "S4" in name and "A4" not in name:
        candidates = axes.get(4, [])
        if len(candidates) < 2:
            return None
        return _best_alignment(
            [
                np.eye(3) @ _frame(first * first_sign, second * second_sign).T
                for first in candidates
                for second in candidates
                if abs(np.dot(first, second)) <= tolerance * 10
                for first_sign in (-1, 1)
                for second_sign in (-1, 1)
            ],
            tolerance,
        )
    elif "A4" in name:
        candidates = axes.get(2, [])
        if len(candidates) < 2:
            return None
        return _best_alignment(
            [
                np.eye(3) @ _frame(first * first_sign, second * second_sign).T
                for first in candidates
                for second in candidates
                if abs(np.dot(first, second)) <= tolerance * 10
                for first_sign in (-1, 1)
                for second_sign in (-1, 1)
            ],
            tolerance,
        )
    else:
        proper_orders = sorted(axes)
        if not proper_orders:
            return None
        n_axis = axes[max(proper_orders)][0]
        if name.startswith("D"):
            candidates = [
                axis for axis in axes.get(2, [])
                if abs(np.dot(axis, n_axis)) <= tolerance * 10
            ]
            if candidates:
                secondary_axes = candidates
            else:
                secondary_axes = [
                    normal for matrix in transforms
                    if np.linalg.det(matrix) < 0
                    and _matrix_order(matrix, tolerance * 10) == 2
                    for normal in [_negative_axis(matrix)]
                    if normal is not None
                    and abs(np.dot(normal, n_axis)) <= tolerance * 10
                ]
            if not secondary_axes:
                return None
            target = _frame(
                np.array([0.0, 0.0, 1.0]),
                np.array([1.0, 0.0, 0.0]),
            )
            candidates = [
                target @ _frame(n_axis * n_sign, axis * axis_sign).T
                for axis in secondary_axes
                for n_sign in (-1, 1)
                for axis_sign in (-1, 1)
            ]
            return _best_alignment(candidates, tolerance)
        else:
            candidates = [
                _frame(
                    np.array([0.0, 0.0, 1.0]),
                    np.array([1.0, 0.0, 0.0]),
                ) @ _frame(n_axis * sign, np.array([1.0, 0.0, 0.0])).T
                for sign in (-1, 1)
            ]
            return _best_alignment(candidates, tolerance)


def _rot3_from_matrix(matrix):
    """Return a proper rotation transform for a 3x3 rotation matrix."""
    trace = np.trace(matrix)
    if trace > 0:
        scale = 2 * math.sqrt(trace + 1)
        quaternion = [
            0.25 * scale,
            (matrix[2, 1] - matrix[1, 2]) / scale,
            (matrix[0, 2] - matrix[2, 0]) / scale,
            (matrix[1, 0] - matrix[0, 1]) / scale,
        ]
    else:
        diagonal = np.diag(matrix)
        index = int(np.argmax(diagonal))
        next_index = (index + 1) % 3
        last_index = (index + 2) % 3
        scale = 2 * math.sqrt(
            max(1 + matrix[index, index] - diagonal[next_index] - diagonal[last_index], 0)
        )
        vector = np.zeros(3)
        vector[index] = scale / 4
        vector[next_index] = (
            matrix[next_index, index] + matrix[index, next_index]
        ) / scale
        vector[last_index] = (
            matrix[last_index, index] + matrix[index, last_index]
        ) / scale
        quaternion = [scale / 4, *vector]
    return geomtypes.Rot3(quat=geomtypes.Quat(quaternion))


def _generators(transforms, name, tolerance):
    direct = [
        matrix for matrix in transforms
        if np.linalg.det(matrix) > 0 and _matrix_order(matrix, tolerance * 10) > 1
    ]
    by_order = {}
    for matrix in direct:
        order = _matrix_order(matrix, tolerance * 10)
        axis = _axis(matrix)
        if axis is not None:
            by_order.setdefault(order, []).append(axis)
    by_order = {
        order: _unique_axes(axes, tolerance * 10)
        for order, axes in by_order.items()
    }
    generators = []
    if "A5" in name:
        for order in (3, 5):
            if order in by_order:
                generators.append(
                    f"{order}-fold axis {_format_vector(by_order[order][0])}"
                )
    elif "S4" in name and "A4" not in name:
        axes = by_order.get(4, [])
        pair = next(
            (
                (first, second)
                for index, first in enumerate(axes)
                for second in axes[index + 1:]
                if abs(np.dot(first, second)) <= tolerance * 10
            ),
            None,
        )
        if pair is not None:
            generators.extend(
                f"4-fold axis {_format_vector(axis)}" for axis in pair
            )
    elif name.startswith("D"):
        order = max(by_order)
        n_axis = by_order[order][0]
        generators.append(
            f"{order}-fold axis {_format_vector(n_axis)}"
        )
        half_turn = next(
            (
                axis for axis in by_order.get(2, [])
                if abs(np.dot(axis, n_axis)) <= tolerance * 10
            ),
            None,
        )
        if half_turn is not None:
            generators.append(
                f"2-fold axis {_format_vector(half_turn)}"
            )
    elif by_order:
        order = max(by_order)
        generators.append(
            f"{order}-fold axis {_format_vector(by_order[order][0])}"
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
    unique = _unique_points(points, tolerance)
    centered = unique - unique.mean(axis=0)
    transforms = _find_transforms(centered, tolerance)
    name = _family_name(transforms, tolerance)
    return SymmetryResult(
        name,
        len(transforms),
        _generators(transforms, name, tolerance),
        _rot3_from_matrix(alignment)
        if (alignment := _alignment_matrix(transforms, name, tolerance)) is not None
        else None,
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
    unique_vertices = _unique_points(vertices, tolerance)
    center = unique_vertices.mean(axis=0)
    points = unique_vertices - center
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
