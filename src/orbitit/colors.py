#!/usr/bin/env python3
"""Defines the standard colours used by this package

It defines RGB colours with values between 0 and 1
"""

#
# Copyright (C) 2010-2024 Marcel Tunnissen
#
# License: GNU Public License version 2
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU General Public License
# as published by the Free Software Foundation; either version 2
# of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not,
# check at http://www.gnu.org/licenses/old-licenses/gpl-2.0.html
# or write to the Free Software Foundation,
#
# -----------------------------------------------------------------
from orbitit import rgb

_FIXED_COLORS = [
    rgb.royalBlue,  # 0
    rgb.yellowGreen,
    rgb.plum,  # 2
    rgb.gold,
    rgb.firebrick,
    rgb.tan,  # 5
    rgb.lightSkyBlue,
    rgb.lightSeaGreen,  # 7
    rgb.slateBlue,
    rgb.yellow,
    rgb.indianRed,  # 10
    rgb.saddleBrown,
]


def _rgb_to_lab(color):
    """Convert an 8-bit RGB color to CIE L*a*b* coordinates."""
    channels = []
    for channel in color:
        channel /= 255
        channels.append(
            ((channel + 0.055) / 1.055) ** 2.4
            if channel > 0.04045
            else channel / 12.92
        )
    red, green, blue = channels
    x = (red * 0.4124 + green * 0.3576 + blue * 0.1805) / 0.95047
    y = red * 0.2126 + green * 0.7152 + blue * 0.0722
    z = (red * 0.0193 + green * 0.1192 + blue * 0.9505) / 1.08883

    def lab_component(value):
        return value ** (1 / 3) if value > 0.008856 else 7.787 * value + 16 / 116

    x, y, z = (lab_component(value) for value in (x, y, z))
    return (116 * y - 16, 500 * (x - y), 200 * (y - z))


def _distinct_colors(count, colors):
    """Return ``count`` colors, maximizing perceptual contrast."""
    if len(colors) >= count:
        return colors[:count]

    levels = list(range(0, 256, 16))
    levels.append(255)
    candidates = [
        (red, green, blue)
        for red in levels
        for green in levels
        for blue in levels
    ]
    candidates = [
        (color, _rgb_to_lab(color))
        for color in candidates
        if color not in colors
    ]
    result = [list(color) for color in colors]
    selected_lab = [_rgb_to_lab(color) for color in result]
    nearest_distances = [
        min(
            sum(
                (channel - selected[channel_index]) ** 2
                for channel_index, channel in enumerate(lab)
            )
            for selected in selected_lab
        )
        for _, lab in candidates
    ]
    while len(result) < count:
        next_index = max(
            range(len(candidates)),
            key=nearest_distances.__getitem__,
        )
        next_color, next_lab = candidates.pop(next_index)
        nearest_distances.pop(next_index)
        result.append(list(next_color))
        selected_lab.append(next_lab)
        for index, (_, candidate_lab) in enumerate(candidates):
            distance = sum(
                (channel - next_lab[channel_index]) ** 2
                for channel_index, channel in enumerate(candidate_lab)
            )
            nearest_distances[index] = min(nearest_distances[index], distance)
    return result


STD_COLORS = _distinct_colors(120, _FIXED_COLORS)


# These colour I took from Gimp after taken pictures of the paper; i.e. it all depends a bit on the
# white balance of the phone, the light that was used the reflection (angle), while the pearl
# colours aren't really one colour.
# So for that reason I adjusted the colours a bit after my liking
CHROMOLUX = {
    "pearl_light_blue": [0x97, 0xA3, 0xA2],
    "pearl_light_mango": [0xEB, 0xC9, 0xBD],
    "pearl_medium_blue": [0x57, 0x75, 0x96],
    "red": [0xE1, 0x0, 0x13],
    "black": [0x19, 0x19, 0x19],
    "bordeaux_red": [0x6D, 0x22, 0x2A],
    "light_pink": [0xEE, 0xD1, 0xCE],
    "pink": [0xE1, 0x8C, 0x96],
}
