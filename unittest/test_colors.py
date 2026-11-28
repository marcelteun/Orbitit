"""Test the standard colour palette."""

import unittest

from orbitit import colors, geom_3d, geomtypes, rgb


class TestColors(unittest.TestCase):
    """Test the standard colour palette."""

    def test_standard_palette_has_120_distinct_rgb_colors(self):
        self.assertEqual(len(colors.STD_COLORS), 120)
        self.assertEqual(len({tuple(color) for color in colors.STD_COLORS}), 120)
        self.assertTrue(
            all(
                len(color) == 3 and all(0 <= channel <= 255 for channel in color)
                for color in colors.STD_COLORS
            )
        )
        self.assertEqual(
            colors.STD_COLORS[:12],
            [
                rgb.royalBlue,
                rgb.yellowGreen,
                rgb.plum,
                rgb.gold,
                rgb.firebrick,
                rgb.tan,
                rgb.lightSkyBlue,
                rgb.lightSeaGreen,
                rgb.slateBlue,
                rgb.yellow,
                rgb.indianRed,
                rgb.saddleBrown,
            ],
        )

    def test_simple_shape_uses_distinct_default_colors_per_face(self):
        shape = geom_3d.SimpleShape(
            vs=[
                geomtypes.Vec3([0, 0, 0]),
                geomtypes.Vec3([1, 0, 0]),
                geomtypes.Vec3([0, 1, 0]),
                geomtypes.Vec3([0, 0, 1]),
            ],
            fs=[[0, 1, 2], [0, 1, 3], [0, 2, 3]],
        )

        self.assertEqual(shape.shape_colors[1], (0, 1, 2))
        self.assertEqual(
            shape.shape_colors[0],
            tuple(colors.STD_COLORS[:3]),
        )

