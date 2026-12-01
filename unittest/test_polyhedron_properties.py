"""Tests for polyhedron topology diagnostics and repair."""

import unittest

from orbitit import geom_3d, geomtypes, polyhedron_properties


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

