"""Test default colours for OFF files without face colours."""

import unittest
from pathlib import Path

from orbitit import colors, geom_3d


class TestOffColors(unittest.TestCase):
    """Test default colours for imported OFF files."""

    def test_uncoloured_off_faces_get_distinct_default_colors(self):
        filename = (
            Path(__file__).parents[1]
            / "out/noble/Second_noble_kipravogrammic_hexecontahedron.off"
        )
        with filename.open() as fd:
            shape = geom_3d.read_off_file(fd, regen_edges=False)

        face_colors, face_indices = shape.face_props["colors"]
        self.assertEqual(len(shape.fs), 60)
        self.assertEqual(len(face_indices), len(shape.fs))
        self.assertEqual(
            len({tuple(face_colors[index]) for index in face_indices}),
            len(shape.fs),
        )
        self.assertEqual(
            tuple(face_colors[0]),
            tuple(colors.STD_COLORS[0]),
        )

