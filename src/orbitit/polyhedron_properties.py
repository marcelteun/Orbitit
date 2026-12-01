"""Topology diagnostics and repair helpers for displayed polyhedra."""

from __future__ import annotations

import copy
import math
import time
from collections import Counter, defaultdict
from dataclasses import dataclass

DEFAULT_TOLERANCE_FRACTION = 1e-6
GEOMETRIC_TOLERANCE_FRACTION = 1e-6
DEFAULT_REPAIR_TIME_LIMIT = 5.0


@dataclass(frozen=True)
class ShellAnalysis:
    """Analysis of one indexed face-connected shell."""

    face_indices: tuple[int, ...]
    vertex_indices: tuple[int, ...]
    edge_count: int
    boundary_edges: int
    over_shared_edges: int
    exact_two_edges: bool
    geometric_closed: bool
    degenerate: bool
    euler_characteristic: int | None


@dataclass(frozen=True)
class ShapeAnalysis:
    """Topology and geometric diagnostics for one simple shape."""

    vertex_count: int
    referenced_vertex_count: int
    face_count: int
    edge_count: int
    valid_edge_count: int
    unused_vertices: tuple[int, ...]
    malformed_faces: tuple[str, ...]
    boundary_edges: int
    over_shared_edges: int
    exact_two_edges: bool
    geometric_closed: bool | None
    degenerate: bool
    shells: tuple[ShellAnalysis, ...]

    @property
    def analyzable(self):
        """Return whether topology operations are safe for this shape."""
        return not self.malformed_faces and not self.degenerate

    @property
    def repairable(self):
        """Return whether best-effort topology repair is safe."""
        return not self.malformed_faces


def _bbox_diagonal(vertices):
    """Return the diagonal of the vertex bounding box."""
    if not vertices:
        return 0.0
    return math.sqrt(
        sum(
            (
                max(vertex[axis] for vertex in vertices)
                - min(vertex[axis] for vertex in vertices)
            )
            ** 2
            for axis in range(3)
        )
    )


def default_tolerance(shape):
    """Return the default merge tolerance for a shape."""
    return _bbox_diagonal(shape.vs) * DEFAULT_TOLERANCE_FRACTION


def _face_edges(face):
    """Yield unordered indexed edges from one face."""
    for index, vertex in enumerate(face):
        other = face[(index + 1) % len(face)]
        if vertex != other:
            yield tuple(sorted((vertex, other)))


def _validate_faces(vertices, faces):
    """Return explicit face diagnostics."""
    errors = []
    for face_index, face in enumerate(faces):
        if len(face) < 3:
            errors.append(f"Face {face_index + 1} has fewer than three vertices")
            continue
        if any(vertex < 0 or vertex >= len(vertices) for vertex in face):
            errors.append(f"Face {face_index + 1} references an invalid vertex")
            continue
        if len(set(face)) < 3:
            errors.append(f"Face {face_index + 1} has repeated vertices")
            continue
        if any(face[index] == face[(index + 1) % len(face)] for index in range(len(face))):
            errors.append(f"Face {face_index + 1} has a zero-length edge")
    return tuple(errors)


def _weld_vertices(vertices, tolerance):
    """Map vertices to geometric representatives within ``tolerance``."""
    if tolerance <= 0:
        return list(range(len(vertices)))
    representatives = []
    result = []
    for vertex in vertices:
        for representative_index, representative in enumerate(representatives):
            if (vertex - representative).norm() <= tolerance:
                result.append(representative_index)
                break
        else:
            result.append(len(representatives))
            representatives.append(vertex)
    return result


def _shells(faces):
    """Return face-index groups connected through indexed edges."""
    edge_faces = defaultdict(list)
    for face_index, face in enumerate(faces):
        for edge in _face_edges(face):
            edge_faces[edge].append(face_index)
    adjacent = defaultdict(set)
    for face_indices in edge_faces.values():
        for face_index in face_indices:
            adjacent[face_index].update(face_indices)

    result = []
    remaining = set(range(len(faces)))
    while remaining:
        first = min(remaining)
        stack = [first]
        remaining.remove(first)
        shell = []
        while stack:
            face_index = stack.pop()
            shell.append(face_index)
            for neighbour in adjacent[face_index]:
                if neighbour in remaining:
                    remaining.remove(neighbour)
                    stack.append(neighbour)
        result.append(tuple(sorted(shell)))
    return tuple(result)


def _absolute_volume(vertices, faces):
    """Return a winding-independent volume estimate for triangulated faces."""
    if not vertices or not faces:
        return 0.0
    reference = vertices[0]
    volume = 0.0
    for face in faces:
        for index in range(1, len(face) - 1):
            first = vertices[face[0]] - reference
            second = vertices[face[index]] - reference
            third = vertices[face[index + 1]] - reference
            volume += abs(first * second.cross(third)) / 6.0
    return volume


def _geometric_shell_status(vertices, faces, tolerance):
    """Return geometric closure and degeneracy for a face-connected shell."""
    if not faces:
        return False, True
    welded = _weld_vertices(vertices, tolerance)
    geometric_edges = Counter()
    for face in faces:
        for index, vertex in enumerate(face):
            other = face[(index + 1) % len(face)]
            edge = tuple(sorted((welded[vertex], welded[other])))
            if edge[0] != edge[1]:
                geometric_edges[edge] += 1
    closed = bool(geometric_edges) and all(count == 2 for count in geometric_edges.values())
    volume = _absolute_volume(vertices, faces)
    scale = _bbox_diagonal(vertices)
    degenerate = scale == 0 or volume <= scale**3 * 1e-6
    return closed and not degenerate, degenerate


def analyze_shape(shape, geometric_tolerance=None):
    """Analyze one ``SimpleShape`` behind a compact result interface."""
    vertices = shape.vs
    display_vertices = [
        shape.orientation * vertex for vertex in vertices
    ]
    faces = shape.fs
    malformed = _validate_faces(vertices, faces)
    tolerance = (
        _bbox_diagonal(vertices) * GEOMETRIC_TOLERANCE_FRACTION
        if geometric_tolerance is None
        else geometric_tolerance
    )
    edge_faces = defaultdict(list)
    for face_index, face in enumerate(faces):
        if face_index < len(faces) and not any(
            message.startswith(f"Face {face_index + 1} ") for message in malformed
        ):
            for edge in _face_edges(face):
                edge_faces[edge].append(face_index)

    referenced = {vertex for face in faces for vertex in face if 0 <= vertex < len(vertices)}
    shells = []
    for face_indices in _shells(faces) if not malformed else ():
        shell_faces = [faces[index] for index in face_indices]
        shell_vertices = sorted({vertex for face in shell_faces for vertex in face})
        shell_edges = {
            edge: edge_faces[edge]
            for face_index in face_indices
            for edge in _face_edges(faces[face_index])
        }
        shell_boundary = sum(len(indices) == 1 for indices in shell_edges.values())
        shell_over_shared = sum(len(indices) > 2 for indices in shell_edges.values())
        shell_exact_two = bool(shell_edges) and all(
            len(indices) == 2 for indices in shell_edges.values()
        )
        geometric_closed, degenerate = _geometric_shell_status(
            display_vertices,
            shell_faces,
            tolerance,
        )
        euler = None
        if shell_exact_two and geometric_closed:
            euler = len(shell_vertices) - len(shell_edges) + len(face_indices)
        shells.append(
            ShellAnalysis(
                face_indices=face_indices,
                vertex_indices=tuple(shell_vertices),
                edge_count=len(shell_edges),
                boundary_edges=shell_boundary,
                over_shared_edges=shell_over_shared,
                exact_two_edges=shell_exact_two,
                geometric_closed=geometric_closed,
                degenerate=degenerate,
                euler_characteristic=euler,
            )
        )

    return ShapeAnalysis(
        vertex_count=len(vertices),
        referenced_vertex_count=len(referenced),
        face_count=len(faces),
        edge_count=len(edge_faces),
        valid_edge_count=sum(
            len(indices) == 2 for indices in edge_faces.values()
        ),
        unused_vertices=tuple(index for index in range(len(vertices)) if index not in referenced),
        malformed_faces=malformed,
        boundary_edges=sum(len(indices) == 1 for indices in edge_faces.values()),
        over_shared_edges=sum(len(indices) > 2 for indices in edge_faces.values()),
        exact_two_edges=bool(edge_faces) and all(
            len(indices) == 2 for indices in edge_faces.values()
        ),
        geometric_closed=(
            None
            if malformed
            else all(shell.geometric_closed for shell in shells) if shells else False
        ),
        degenerate=bool(malformed) or any(shell.degenerate for shell in shells) or not faces,
        shells=tuple(shells),
    )


def remove_unused_vertices(shape):
    """Return a copy without vertices that are not referenced by any face."""
    analysis = analyze_shape(shape)
    if not analysis.unused_vertices:
        return copy.deepcopy(shape)
    used = sorted(
        {vertex for face in shape.fs for vertex in face if 0 <= vertex < len(shape.vs)}
    )
    remap = {old: new for new, old in enumerate(used)}
    result = copy.deepcopy(shape)
    result.vertex_props = {
        "vs": [shape.vs[index] for index in used],
        "ns": [shape.ns[index] for index in used] if shape.ns else [],
    }
    result.face_props = {
        "fs": [[remap[vertex] for vertex in face] for face in shape.fs],
        "colors": copy.deepcopy(shape.shape_colors),
    }
    result.regen_edges()
    return result


def _merge_pair(shape, first, second):
    """Return a copy with two vertex indices merged."""
    result = copy.deepcopy(shape)
    first_vertex = result.vs[first]
    second_vertex = result.vs[second]
    merged = (first_vertex + second_vertex) / 2
    result.vertex_props = {
        "vs": [
            merged if index == second else vertex
            for index, vertex in enumerate(result.vs)
        ]
    }
    result.face_props = {
        "fs": [
            [first if vertex == second else vertex for vertex in face]
            for face in result.fs
        ],
        "colors": copy.deepcopy(result.shape_colors),
    }
    return _remove_vertex_index(result, second)


def _remove_vertex_index(shape, removed):
    """Remove one vertex and adjust face indices."""
    result = copy.deepcopy(shape)
    remaining = [index for index in range(len(result.vs)) if index != removed]
    remap = {old: new for new, old in enumerate(remaining)}
    result.vertex_props = {"vs": [result.vs[index] for index in remaining]}
    result.face_props = {
        "fs": [[remap[vertex] for vertex in face] for face in result.fs],
        "colors": copy.deepcopy(result.shape_colors),
    }
    result.regen_edges()
    return result


def _merge_close_vertices(shape, tolerance):
    """Merge all vertices within tolerance in one topology update."""
    mapping = _weld_vertices(shape.vs, tolerance)
    groups = defaultdict(list)
    for index, representative in enumerate(mapping):
        groups[representative].append(index)
    if len(groups) == len(shape.vs):
        return copy.deepcopy(shape)

    merged_vertices = []
    remap = {}
    for new_index, indices in enumerate(groups.values()):
        vertex_type = shape.vs[indices[0]].__class__
        merged_vertices.append(
            vertex_type(
                [
                    sum(shape.vs[index][axis] for index in indices) / len(indices)
                    for axis in range(3)
                ]
            )
        )
        remap.update({index: new_index for index in indices})

    result = copy.deepcopy(shape)
    result.vertex_props = {
        "vs": merged_vertices,
        "ns": (
            [shape.ns[indices[0]] for indices in groups.values()]
            if shape.ns
            else []
        ),
    }
    result.face_props = {
        "fs": [[remap[vertex] for vertex in face] for face in shape.fs],
        "colors": copy.deepcopy(shape.shape_colors),
    }
    result.regen_edges()
    return result


def _split_over_shared_edges(shape):
    """Duplicate endpoints so groups of four shared faces become two edges."""
    result = copy.deepcopy(shape)
    edge_faces = defaultdict(list)
    for face_index, face in enumerate(result.fs):
        for edge_index, vertex in enumerate(face):
            other = face[(edge_index + 1) % len(face)]
            edge_faces[tuple(sorted((vertex, other)))].append(face_index)
    for edge, face_indices in edge_faces.items():
        for offset in range(2, len(face_indices) - 1, 2):
            selected = face_indices[offset : offset + 2]
            if len(selected) < 2:
                break
            remap = {}
            for vertex in edge:
                remap[vertex] = len(result.vs)
                result.vs.append(copy.deepcopy(result.vs[vertex]))
            for face_index in selected:
                result.fs[face_index] = [
                    remap.get(vertex, vertex) for vertex in result.fs[face_index]
                ]
    result.vertex_props = {"vs": result.vs}
    result.face_props = {
        "fs": result.fs,
        "colors": copy.deepcopy(shape.shape_colors),
    }
    result.regen_edges()
    return result


def _repair_score(analysis):
    """Return the lexicographic score required by the repair design."""
    return (
        analysis.valid_edge_count,
        -analysis.boundary_edges - analysis.over_shared_edges,
        -len(analysis.unused_vertices),
        -analysis.vertex_count,
    )


def repair_shape(
    shape,
    tolerance,
    time_limit=DEFAULT_REPAIR_TIME_LIMIT,
    remove_unused=False,
    cancel_event=None,
    progress_callback=None,
):
    """Return a best-effort repaired copy and whether search timed out."""
    started = time.monotonic()
    current = copy.deepcopy(shape)
    if cancel_event is not None and cancel_event.is_set():
        return current, True
    merged = _merge_close_vertices(current, tolerance)
    if len(merged.vs) < len(current.vs):
        current = merged
        if progress_callback is not None:
            progress_callback(analyze_shape(current))
    current_analysis = analyze_shape(current)
    timed_out = False
    while True:
        if cancel_event is not None and cancel_event.is_set():
            timed_out = True
            break
        if time_limit is not None and time.monotonic() - started >= time_limit:
            timed_out = True
            break
        candidates = [
            (first, second)
            for first, vertex in enumerate(current.vs)
            for second in range(first + 1, len(current.vs))
            if (vertex - current.vs[second]).norm() <= tolerance
        ]
        if not candidates:
            break
        best = None
        best_score = _repair_score(current_analysis)
        for first, second in candidates:
            if cancel_event is not None and cancel_event.is_set():
                timed_out = True
                break
            if time_limit is not None and time.monotonic() - started >= time_limit:
                timed_out = True
                break
            if first >= len(current.vs) or second >= len(current.vs):
                continue
            proposal = _merge_pair(current, first, second)
            score = _repair_score(analyze_shape(proposal))
            if score > best_score:
                best = (first, second, proposal, score)
                best_score = score
        if best is None:
            break
        _, _, current, _ = best
        current_analysis = analyze_shape(current)
        if progress_callback is not None:
            progress_callback(current_analysis)

    current = _split_over_shared_edges(current)
    if remove_unused:
        current = remove_unused_vertices(current)
    return current, timed_out
