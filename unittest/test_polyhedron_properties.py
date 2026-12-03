"""Tests for polyhedron topology diagnostics and repair."""

import unittest
from pathlib import Path
from threading import Event

from orbitit import base, geom_3d, geomtypes, polyhedron_properties
from orbitit import symmetry_properties


def _tetrahedron():
    return geom_3d.SimpleShape(
        [geomtypes.Vec3(vertex) for vertex in (
            (1, 1, 1),
            (-1, -1, 1),
            (-1, 1, -1),
            (1, -1, -1),
        )],
        [[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2]],
    )


class TestAnalyzeShape(unittest.TestCase):
    """Test topology and geometric diagnostics."""

    def test_closed_tetrahedron_has_euler_characteristic(self):
        analysis = polyhedron_properties.analyze_shape(_tetrahedron())

        self.assertTrue(analysis.exact_two_edges)
        self.assertTrue(analysis.geometric_closed)
        self.assertEqual(analysis.shells[0].euler_characteristic, 2)

    def test_tetrahedron_reports_geometric_symmetry(self):
        result = symmetry_properties.analyze_symmetry(
            _tetrahedron(),
            polyhedron_properties.default_tolerance(_tetrahedron()),
        )

        self.assertEqual(result[0].name, "S4A4")
        self.assertEqual(result[0].order, 24)
        self.assertEqual(result[2].order, 24)

    def test_cube_reports_full_octahedral_symmetry(self):
        with (Path(__file__).parent.parent / "out" / "cube_by_squares.off").open() as fd:
            shape = geom_3d.read_off_file(fd)

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )

        self.assertEqual(result[0].name, "S4xI")
        self.assertEqual(result[0].order, 48)
        self.assertEqual(
            len([line for line in result[0].generators if "4-fold axis" in line]),
            2,
        )

    def test_rotated_cube_has_a_default_orientation_alignment(self):
        with (Path(__file__).parent.parent / "out" / "cube_by_squares.off").open() as fd:
            shape = geom_3d.read_off_file(fd)
        shape.orientation = geomtypes.Rot3(axis=[1, 2, 3], angle=0.4)

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )

        self.assertIsNotNone(result[0].alignment)
        shape.orientation = result[0].alignment * shape.orientation
        aligned = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )
        self.assertIsNone(aligned[0].alignment)

    def test_noble_fixture_reports_icosahedral_vertex_symmetry(self):
        shape = base.Orbitit.from_json_file(
            Path(__file__).parent.parent
            / "out"
            / "noble"
            / "Second_noble_kipravogrammic_hexecontahedron.json"
        )
        shape.apply_isoms()
        shape = shape.simple_shape

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )

        self.assertEqual(result[0].name, "A5")
        self.assertEqual(result[0].order, 60)

    def test_noble_off_fixture_reports_icosahedral_face_symmetry(self):
        with (
            Path(__file__).parent.parent
            / "out"
            / "noble"
            / "test_Second_noble_kipravogrammic_hexecontahedron.off"
        ).open() as fd:
            shape = geom_3d.read_off_file(fd)

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )

        self.assertEqual(result[2].name, "A5")
        self.assertEqual(result[2].order, 60)

    def test_ih_alignment_places_a_two_fold_axis_on_z(self):
        with (
            Path(__file__).parent.parent
            / "out"
            / "noble"
            / "off"
            / "Ih-6-60-180-60-W7892-(tD-2.1).off"
        ).open() as fd:
            shape = geom_3d.read_off_file(fd)

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )[0]
        shape.orientation = result.alignment * shape.orientation
        half_turn = geomtypes.Rot3(axis=[0, 0, 1], angle=3.141592653589793)
        vertices = [shape.orientation * vertex for vertex in shape.vs]
        error = max(
            min((half_turn * vertex - other).norm() for other in vertices)
            for vertex in vertices
        )

        self.assertLess(error, 1e-8)

    def test_d3xi_reports_an_orthogonal_half_turn_axis(self):
        with (Path(__file__).parent.parent / "out" / "triangles_d3xi_off_pos.off").open() as fd:
            shape = geom_3d.read_off_file(fd)

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )[0]

        self.assertEqual(result.name, "D3xI")
        self.assertTrue(any("3-fold axis" in line for line in result.generators))
        self.assertTrue(any("2-fold axis" in line for line in result.generators))

        shape.orientation = result.alignment * shape.orientation
        third_turn = geomtypes.Rot3(
            axis=[0, 0, 1],
            angle=2 * 3.141592653589793 / 3,
        )
        vertices = [shape.orientation * vertex for vertex in shape.vs]
        error = max(
            min((third_turn * vertex - other).norm() for other in vertices)
            for vertex in vertices
        )
        self.assertLess(error, 1e-8)

    def test_planar_d3c3_fixture_reports_d3c3(self):
        with (Path(__file__).parent.parent / "out" / "triangles_d3c3_off_pos.off").open() as fd:
            shape = geom_3d.read_off_file(fd)

        result = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )[0]

        self.assertEqual(result.name, "D3C3")
        self.assertEqual(result.order, 6)

    def test_unused_vertex_is_reported_separately_from_used_vertices(self):
        shape = _tetrahedron()
        shape.vs.append(geomtypes.Vec3([10, 11, 12]))

        all_vertices, used_vertices, _ = symmetry_properties.analyze_symmetry(
            shape,
            polyhedron_properties.default_tolerance(shape),
        )

        self.assertEqual(all_vertices.name, "E")
        self.assertEqual(used_vertices.name, "S4A4")

    def test_duplicate_indices_keep_indexed_edges_distinct(self):
        shape = _tetrahedron()
        shape.vs.extend([geomtypes.Vec3(vertex) for vertex in shape.vs[:2]])
        shape.fs[1] = [4, 3, 1]
        shape.faces_updated()

        analysis = polyhedron_properties.analyze_shape(shape)

        self.assertFalse(analysis.exact_two_edges)
        self.assertTrue(analysis.geometric_closed)

    def test_unused_vertices_are_removed(self):
        shape = _tetrahedron()
        shape.vs.append(geomtypes.Vec3([10, 10, 10]))
        analysis = polyhedron_properties.analyze_shape(shape)

        cleaned = polyhedron_properties.remove_unused_vertices(shape)

        self.assertEqual(analysis.unused_vertices, (4,))
        self.assertEqual(len(cleaned.vs), 4)
        self.assertEqual(cleaned.fs, shape.fs)

    def test_malformed_faces_are_reported(self):
        shape = geom_3d.SimpleShape(
            [geomtypes.Vec3([0, 0, 0])],
            [],
        )

        analysis = polyhedron_properties.analyze_shape(shape)

        self.assertTrue(analysis.degenerate)
        self.assertFalse(analysis.analyzable)

    def test_invalid_vertex_indices_are_reported(self):
        shape = geom_3d.SimpleShape(
            [geomtypes.Vec3([0, 0, 0]), geomtypes.Vec3([1, 0, 0])],
            [[0, 1, 2]],
        )

        analysis = polyhedron_properties.analyze_shape(shape)

        self.assertFalse(analysis.analyzable)
        self.assertIsNone(analysis.geometric_closed)

    def test_open_surface_is_repairable(self):
        shape = geom_3d.SimpleShape(
            [
                geomtypes.Vec3([0, 0, 0]),
                geomtypes.Vec3([1, 0, 0]),
                geomtypes.Vec3([0, 1, 0]),
            ],
            [[0, 1, 2]],
        )

        analysis = polyhedron_properties.analyze_shape(shape)

        self.assertFalse(analysis.analyzable)
        self.assertTrue(analysis.repairable)

    def test_repair_merges_duplicate_coordinates(self):
        shape = _tetrahedron()
        shape.vs.extend([geomtypes.Vec3(vertex) for vertex in shape.vs[:2]])
        shape.fs[1] = [4, 3, 1]
        shape.faces_updated()

        repaired, timed_out = polyhedron_properties.repair_shape(
            shape,
            1e-5,
            remove_unused=True,
        )
        analysis = polyhedron_properties.analyze_shape(repaired)

        self.assertFalse(timed_out)
        self.assertTrue(analysis.exact_two_edges)
        self.assertEqual(analysis.unused_vertices, ())

    def test_bulk_vertex_merge_preserves_face_colors(self):
        shape = _tetrahedron()
        shape.vs.extend([geomtypes.Vec3(vertex) for vertex in shape.vs[:2]])
        shape.fs[1] = [4, 3, 1]
        shape.faces_updated()
        colors = shape.shape_colors

        repaired, timed_out = polyhedron_properties.repair_shape(
            shape,
            1e-5,
            remove_unused=True,
        )

        self.assertFalse(timed_out)
        self.assertTrue(polyhedron_properties.analyze_shape(repaired).exact_two_edges)
        self.assertEqual(repaired.shape_colors, colors)

    def test_repair_cancellation_returns_best_result(self):
        cancel_event = Event()
        cancel_event.set()

        repaired, timed_out = polyhedron_properties.repair_shape(
            _tetrahedron(),
            1e-5,
            time_limit=60,
            cancel_event=cancel_event,
        )

        self.assertTrue(timed_out)
        self.assertEqual(repaired.fs, _tetrahedron().fs)

    def test_repair_reports_improvements(self):
        shape = _tetrahedron()
        shape.vs.extend([geomtypes.Vec3(vertex) for vertex in shape.vs[:2]])
        shape.fs[1] = [4, 3, 1]
        shape.faces_updated()
        progress = []

        polyhedron_properties.repair_shape(
            shape,
            1e-5,
            progress_callback=progress.append,
        )

        self.assertTrue(progress)
        self.assertGreater(
            progress[-1].valid_edge_count,
            polyhedron_properties.analyze_shape(shape).valid_edge_count,
        )

    def test_repair_merges_loose_cube_vertices(self):
        with (Path(__file__).parent.parent / "out" / "cube_by_loose_squares.off").open() as fd:
            shape = geom_3d.read_off_file(fd)

        repaired, timed_out = polyhedron_properties.repair_shape(
            shape,
            polyhedron_properties.default_tolerance(shape),
            time_limit=60,
            remove_unused=True,
        )
        analysis = polyhedron_properties.analyze_shape(repaired)

        self.assertFalse(timed_out)
        self.assertEqual(analysis.vertex_count, 8)
        self.assertTrue(analysis.exact_two_edges)
        self.assertTrue(analysis.geometric_closed)

    def test_repair_without_time_limit_still_supports_cancellation(self):
        cancel_event = Event()
        cancel_event.set()

        _, timed_out = polyhedron_properties.repair_shape(
            _tetrahedron(),
            1e-5,
            time_limit=None,
            cancel_event=cancel_event,
        )

        self.assertTrue(timed_out)

