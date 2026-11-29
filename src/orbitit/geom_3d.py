#!/usr/bin/env python
"""
Geometry types specifically related to 3D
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
# ------------------------------------------------------------------
# Old sins:
# pylint: disable=too-many-lines,too-many-return-statements,
# pylint: disable=too-many-locals,too-many-statements,too-many-ancestors
# pylint: disable=too-many-instance-attributes,too-many-arguments
# pylint: disable=too-many-positional-arguments
# pylint: disable=too-many-branches,too-many-nested-blocks
# pylint: disable=too-few-public-methods,too-many-public-methods


from abc import ABC
import copy
from functools import reduce
from itertools import combinations
import logging
import math
import wx

from OpenGL import GL
from OpenGL import GLU

from orbitit import colors as color_palette
from orbitit import base, geom_2d, geomtypes, glue, indent, isometry, PS, rgb, Scenes3D


def vec(x, y, z):
    """Return 3D vector type."""
    return geomtypes.Vec3([x, y, z])


def _project_vertices_to_sphere(vertices, radius):
    """Return vertices projected from the origin onto a sphere."""
    if not math.isfinite(radius) or radius <= 0:
        raise ValueError("Sphere radius must be a finite positive number")
    projected = []
    for vertex in vertices:
        vertex = geomtypes.Vec3(vertex)
        norm = vertex.norm()
        if norm == 0:
            raise ValueError("Cannot project a vertex at the sphere centre")
        projected.append(radius * vertex / norm)
    return projected


def gl_vertex_pointer(v):
    """Wrapper of GL.glVertexPointerf to disable pylint no-member issue."""
    return GL.glVertexPointerf(v)  # pylint: disable=no-member


def gl_normal_pointer(v):
    """Wrapper of GL.glNormalPointerf to disable pylint no-member issue."""
    return GL.glNormalPointerf(v)  # pylint: disable=no-member


def gl_draw_elements(s, e):
    """Wrapper of GL.glDrawElementsui to disable pylint no-member issue."""
    return GL.glDrawElementsui(s, e)  # pylint: disable=no-member


def _is_self_intersecting_face(vertices):
    """Return whether a polygon has intersections between non-adjacent edges."""
    face = Face(vertices)
    return any(
        isinstance(key, tuple)
        and (key[1] - key[0]) not in (1, len(face) - 1)
        for key in face.edge_intersections
    )


def _draw_tessellated_face(vertices):
    """Draw a self-intersecting polygon using GLU's nonzero winding rule."""
    tess = GLU.gluNewTess()
    GLU.gluTessProperty(
        tess,
        GLU.GLU_TESS_WINDING_RULE,
        GLU.GLU_TESS_WINDING_NONZERO,
    )
    GLU.gluTessCallback(tess, GLU.GLU_TESS_BEGIN, GL.glBegin)
    GLU.gluTessCallback(tess, GLU.GLU_TESS_VERTEX, GL.glVertex3dv)
    GLU.gluTessCallback(tess, GLU.GLU_TESS_END, GL.glEnd)
    GLU.gluTessCallback(
        tess,
        GLU.GLU_TESS_COMBINE,
        lambda coords, _vertex_data, _weights: list(coords),
    )
    GLU.gluTessBeginPolygon(tess, None)
    GLU.gluTessBeginContour(tess)
    for vertex in vertices:
        GLU.gluTessVertex(tess, vertex, vertex)
    GLU.gluTessEndContour(tess)
    GLU.gluTessEndPolygon(tess)
    GLU.gluDeleteTess(tess)


def _color_to_gl(color):
    """Convert byte RGB(A) values to OpenGL's normalized color channels."""
    gl_color = [channel / 255 for channel in color[:3]]
    if len(color) == 3:
        return gl_color
    alpha = color[3]
    if alpha > 1:
        alpha /= 255
    gl_color.append(min(max(alpha, 0), 1))
    return gl_color


E = geomtypes.E  # Identity
I = geomtypes.I  # Central inversion

# constant that have deal with angles
TWO_PI = math.pi * 2
RAD2DEG = 180.0 / math.pi
DEG2RAD = math.pi / 180
R1_2 = math.pi  # 1/2 of a circle

R1_3 = 2 * math.pi / 3  # 1/3 of a circle
R2_3 = 2 * R1_3  # 2/3 of a circle

R1_4 = math.pi / 2  # 1/4 of a circle
R3_4 = 3 * R1_4  # 3/4 of a circle

R1_5 = 2 * math.pi / 5  # 1/5 of a circle
R2_5 = 2 * R1_5  # 2/5 of a circle
R3_5 = 3 * R1_5  # 3/5 of a circle
R4_5 = 4 * R1_5  # 4/5 of a circle

V2 = math.sqrt(2)
V3 = math.sqrt(3)
V5 = math.sqrt(5)

TAU = (V5 + 1) / 2

# rotation needed from standard isometries.A4 where the z-axis is shared with a 2-fold axis to a
# position where the z-axis is shared with a 3-fold axis.
A4_Z_O2_TO_O3 = geomtypes.Rot3(angle=math.atan(V2), axis=geomtypes.Vec3([1, 1, 0]))
A4_Z_O2_TO_O3 = (
    geomtypes.Rot3(angle=math.pi / 4, axis=geomtypes.Vec3([0, 0, 1])) * A4_Z_O2_TO_O3
)

S4_Z_O4_TO_O3 = A4_Z_O2_TO_O3
S4_Z_O4_TO_O2 = geomtypes.Rot3(angle=math.pi / 4, axis=geomtypes.Vec3([0, 1, 0]))

# rotation needed from standard isometries.A5 where the z-axis is shared with a 2-fold axis to a
# position where the z-axis is shared with a 5-fold axis
A5_Z_O2_TO_O5 = geomtypes.Rot3(angle=math.atan(TAU), axis=geomtypes.Vec3([1, 0, 0]))

# rotation needed from standard isometries.A5 where the z-axis is shared with a 2-fold axis to a
# position where the z-axis is shared with a 3-fold axis
A5_Z_O2_TO_O3 = geomtypes.Rot3(angle=math.atan(2 - TAU), axis=geomtypes.Vec3([1, 0, 0]))


def is_int(int_str):
    """Return whether the string represents an integer."""
    try:
        _ = int(int_str)
        return True
    except ValueError:
        return False


def read_off_file(fd, regen_edges=True, name=""):
    """Reads an the std 'off' format of a 3D object and returns an object of the
    SimpleShape class.

    fd: the file descriptor of a file that is opened with read permissions.
    regen_edges: if set to True then the shape will recreate the edges for all faces, i.e. all faces
        will be surrounded by edges. Edges will be filtered so that shared edges between faces, i.e.
        edges that have the same vertex index, only appear once. The creation of edges is not
        optimised and can take a long time.
    return: an object of the SimpleShape class.
    """
    states = {"checkOff": 0, "readSizes": 1, "readVs": 2, "readFs": 3, "readOk": 4}
    no_of_vs = 0
    no_of_fs = 0
    no_of_es = 0
    # Initialise all for pylint, though state machine will take care of most
    vs = []
    es = []
    fs = []
    cols = []
    face_cols = []
    i = 0
    # A dictionary where the key and value pairs are exchanged, for debugging
    # purposes:
    states_to_name = {value: key for key, value in states.items()}
    state = states["checkOff"]
    vertex_radius = 0
    edge_radius = 0
    for line in fd:
        words = line.split()
        if len(words) > 0 and words[0][0] != "#":
            if state == states["checkOff"]:
                if words[0] == "OFF":
                    state = states["readSizes"]
                else:
                    break
                logging.debug("OFF file format recognised")
            elif state == states["readSizes"]:
                # the function assumes: no comments in beween the 3 nrs
                assert words[0].isdigit()
                assert words[1].isdigit()
                assert words[2].isdigit()
                no_of_vs = int(words[0])
                no_of_fs = int(words[1])
                no_of_es = int(words[2])
                # Dont check Euler: in a compound for each part F + V - E = 2
                # So the difference 2 becomes 2n for a compound of n.
                # assert no_of_es + 2 == no_of_fs + no_of_vs
                state = states["readVs"]
                vs = []
                logging.debug(
                    "will read %d vertices, %d faces and %d edges",
                    no_of_vs,
                    no_of_fs,
                    no_of_es,
                )
            elif state == states["readVs"]:
                # the function assumes: no comments in beween (x, y, z) of vs
                vs.append(geomtypes.Vec3(words[0:3]))
                logging.debug("V[%d] = %s", i, vs[-1])
                i = i + 1
                if i == no_of_vs:
                    state = states["readFs"]
                    fs = []
                    cols = []
                    face_cols = list(range(no_of_fs))
                    i = 0
                    if no_of_fs == 0:
                        state = states["readOk"]
                        logging.info("Note: the OFF file only contains vertices")
                        vertex_radius = 0.05
            elif state == states["readFs"]:
                # the function assumes: no comments in beween "q i0 .. iq-1 r g b"
                assert words[0].isdigit(), f"error interpreting line as face {words}"
                len_f = int(words[0])
                if len_f > 0:
                    assert len(words) >= len_f + 4 or len(words) == len_f + 1
                    face = [int(words[j]) for j in range(1, len_f + 1)]
                    if len_f >= 3:
                        fs.append(face)
                        if len(words) == len_f + 1:
                            cols.append(
                                color_palette.STD_COLORS[
                                    (len(fs) - 1) % len(color_palette.STD_COLORS)
                                ]
                            )
                        else:
                            if is_int(words[len_f + 1]):
                                cols.append(
                                    [int(words[j]) for j in range(len_f + 1, len_f + 4)]
                                )
                            else:
                                cols.append(
                                    [
                                        int(255 * float(words[j]))
                                        for j in range(len_f + 1, len_f + 4)
                                    ]
                                )
                        logging.debug("face[%d] = %s", i, fs[-1])
                        logging.debug("col[%d] = %s", i, cols[-1])
                    else:
                        if len_f == 2:
                            # this is an edge really...
                            es.extend(face)
                            edge_radius = 0.15
                            logging.debug("face[%d] = %s is an edge", i, face)
                            # what about different edge colours?
                        else:
                            # since vertices are defined explicitely, show them
                            vertex_radius = 0.05
                            logging.info(
                                "ignoring face %d with only %d vertices", i, len_f
                            )
                    i = i + 1
                    if i == no_of_fs:
                        state = states["readOk"]
                        break
            else:
                break
    assert state == states["readOk"], (
        f"EOF occurred while not done reading:\n"
        f"\tWould read {no_of_vs} vertices and {no_of_fs} faces;\n"
        f"\tcurrent state {states_to_name[state]} with {i} items read"
    )
    shape = SimpleShape(vs, fs, es, colors=(cols, face_cols))
    # Note that Orbitit's panel.setShape will ignore these anyway...
    if vertex_radius != 0:
        shape.vertex_props = {"radius": vertex_radius}
    if edge_radius != 0:
        shape.edge_props = {"radius": edge_radius}
    if name != "":
        shape.name = name
    # If the file defines edges (faces of length 2) then don't recreate any
    # edges, even if requested
    if regen_edges and len(es) == 0:
        shape.regen_edges()
    return shape


def save_file(fd, shape):
    """
    Save a shape in a file descriptor

    The caller still need to close the filde descriptor afterwards
    """
    fd.write("import orbitit\n")
    fd.write(f"shape = {repr(shape)}")


class Fields:
    """
    This class is an empty class to be able to set some fields, like structures
    in C.
    """


class Line3D(geomtypes.Line):
    """Model a line in 3D

    This can either be infinite lines or line segments.
    """

    def __init__(self, p0, p1=None, v=None, is_segment=False):
        """
        Define a line in 3D space.

        Either specify two distinctive points p0 and p1 on the line or specify
        a base point p0 and directional vector v. Points p0 and p1 should have
        a length of 3 and may be a geom_types.Vec3 type.
        """
        # make sure to have vector types internally
        p0 = geomtypes.Vec3(p0)
        if p1 is None:
            assert v is not None
            v = geomtypes.Vec3(v)
            geomtypes.Line.__init__(self, p0, v=v, d=3, is_segment=is_segment)
        else:
            assert v is None
            p1 = geomtypes.Vec3(p1)
            geomtypes.Line.__init__(self, p0, p1, d=3, is_segment=is_segment)

    # redefine to get vec3 types:
    def _set_points(self, p0, p1):
        """From two points p0 and p1 define the line."""
        self._define_line(p0, p1 - p0)

    def get_point(self, t):
        """Return the point on the line that equals to self.b + t*self.v (or [] when t is None)"""
        if t is not None:
            return self.p + t * self.v
        return []

    def project(self, point):
        """Project a point orthogonally onto the line.

        return: a point (Vec3) in space that is on the line.
        """
        to_point = point - self.p
        return self.v * (to_point * self.v) / (self.v * self.v) + self.p

    def to_point(self, point):
        """Return the orthogonal vector from the line to the point."""
        return point - self.project(point)

    def squared_distance_to(self, point):
        """Return the square distance to a point."""
        # see p81 of E.Lengyel
        q = geomtypes.Vec3(point)
        hyp = q - self.p
        prj_q = hyp * self.v
        return (hyp * hyp) - ((prj_q * prj_q) / (self.v * self.v))

    def discriminant_with_line(self, line):
        """Return the discriminant between two lines as according to p82 of E.Lengyel."""
        dot = self.v * line.v
        return (self.v * self.v) * (line.v * line.v) - dot * dot

    def is_parallel_with(self, line):
        """Return whether the current line is parallel with the specified line."""
        # p82 of E.Lengyel
        return self.discriminant_with_line(line) == 0

    def intersect(self, line):
        """Returns the point of intersection of the lines."""
        assert isinstance(line, Line3D)
        # TODO: add support for plane
        vs = [
            self.p,
            self.p + self.v,
            line.p,
            line.p + line.v,
        ]

        def d(m, n, o, p):
            dmnop = 0
            for i in range(3):
                dmnop += (vs[m - 1][i] - vs[n - 1][i]) * (vs[o - 1][i] - vs[p - 1][i])
            return dmnop

        denom = d(2, 1, 2, 1) * d(4, 3, 4, 3) - d(4, 3, 2, 1) * d(4, 3, 2, 1)
        if geomtypes.FloatHandler.eq(denom, 0):
            return None

        t = (
            d(1, 3, 4, 3) * d(4, 3, 2, 1) - d(1, 3, 2, 1) * d(4, 3, 4, 3)
        ) / denom

        if not self.is_valid_factor(t):
            return None

        intersection = self.get_point(t)
        if geomtypes.FloatHandler.eq(line.squared_distance_to(intersection), 0):
            # even though intersection is on self, it might not be on line, if line is a segment:
            if line.is_segment and not line.is_on_line(intersection):
                intersection = None
            return intersection

        return None

    def __str__(self):
        return f"(x, y, z) = {self.p} + t * {self.v}"


class Face:
    """Model a single face in 3D space."""

    def __init__(self, vs):
        """Initialise object

        vs: a list of 3D coordinates. These are supposed to be lying in one plane. The vertices are
            ordered in the way they are supposed to be connected, either clockwise or counter-
            clockwise.
        """
        self._v = [
            vec(v[0], v[1], v[2])
            for v in vs
        ]

        self._normal = None
        self._normal_n = None
        self._gravity = None
        self._first_vec = None
        self._angles = None
        self._edges = None
        self._edge_intersections = None
        self._sorted_edge_intersections = None

    def __len__(self):
        return len(self._v)

    def __iter__(self):
        return iter(self._v)

    @property
    def vs(self):
        """Return ordered vertices of this face."""
        return self._v

    @property
    def gravity(self):
        """return the point of gravity for the polygon."""
        if self._gravity is None:
            total = vec(0, 0, 0)
            for v in self.vs:
                total += v
            self._gravity = total / len(self.vs)
        return self._gravity

    @property
    def angles(self):
        """Return angles of the vertices with the vector from gravity to first vertex."""
        if self._angles is None:
            axis = self.normal_n
            self._angles = [
                self.first_vec.directed_angle((v - self.gravity).normalize(), axis)
                for v in self.vs
            ]

        # return copy to prevent the caller making unintended changes
        return copy.deepcopy(self._angles)

    def average_angle(self):
        """With the current normal, get the average angle moving from v(n) to v(n+1)

        This can be used to decide in which direction the normal should be. Preferably the angle
        should be positive, for instance for the outline property.

        return: average signed angle in radians with domain: (-pi, pi]
        """
        angles = self.angles
        no_of_vs = len(angles)
        total_angle = 0
        for i, angle_0 in enumerate(angles):
            total_angle += self.ensure_domain(angles[(i + 1) % no_of_vs] - angle_0)
        return total_angle / no_of_vs

    @staticmethod
    def ensure_domain(angle):
        """Ensure that angle is of the domain (-pi, pi]."""
        # To prevent getting the domain [-pi, pi)
        angle = -angle
        # shift up by 180 degrees then use % to get [0, 360) and then subtract 180 again
        angle = ((angle + math.pi) % (2 * math.pi)) - math.pi
        return -angle

    @property
    def edges(self):
        """For each edge return sorted intersections with other edges."""
        if self._edges is None:
            length = len(self)
            edges = [
                Line3D(v_i, self.vs[(i + 1) % length], is_segment=True)
                for i, v_i in enumerate(self.vs)
            ]
            self._edges = edges
        return edges

    @property
    def edge_intersections(self):
        """For each edge return non-sorted intersections with other edges.

        The vertices at the beginning and the end of the edge are included.

        Return:
            An dictionary with two kinds of keys:
                1. Keys that are edge indices, where for edge with index i the starting vertex is
                   self.vs[i] and the end vertex is self.vs[i+1]. The value is a list with points of
                   intersections.
                2. Keys that are 2-tuples, (i, j), where i and j are edge indices, with i < j. The
                   value is a geomtypes.Vec3 point that is the point of intersection between edge i
                   and j.
        """
        if self._edge_intersections is None:
            edges = self.edges
            self._edge_intersections = {i: [] for i in range(len(edges))}
            # Note: no need to calculate the intersection of edge(i) with edge(i+1): they share the
            # vertex(i+1)
            for i, edge in enumerate(edges):
                for j in range(i + 1, len(edges)):
                    meeting_edge = edges[j]
                    intersection = edge.intersect(meeting_edge)
                    if intersection:
                        if intersection not in self._edge_intersections[i]:
                            self._edge_intersections[i].append(intersection)
                        if intersection not in self._edge_intersections[j]:
                            self._edge_intersections[j].append(intersection)
                        self._edge_intersections[(i, j)] = intersection
        return self._edge_intersections

    @property
    def sorted_edge_intersections(self):
        """For each edge return sorted intersections with other edges.

        Return:
            Same as edge_intersections but for each edge the intersections are sorted from closest
            to the beginning vertex to furthest away. As a side effect edge_intersections is sorted
            as well. In fact they refer to the same dictionary.
        """
        # TODO: also sort these clockwise only
        if self._sorted_edge_intersections is None:
            self._sorted_edge_intersections = self.edge_intersections
            for i, intersections in self.edge_intersections.items():
                if isinstance(i, int):
                    intersections.sort(key=lambda v, index=i: (self.vs[index] - v).norm())
        return self._sorted_edge_intersections

    def _from_intersection_get_angle(self, with_vec, from_vertex, to_vertex):
        """Get how much one will turn using the specified vertex.

        Return: an angle between (-pi, pi] where negative values indicate a right turn, positive
            value indicate a left turn and 0 indicates straight.
        """
        try_vec_to = (to_vertex - from_vertex).normalize()
        return with_vec.directed_angle(try_vec_to, self.normal_n, False)

    def _intersecting_edge_turn_right(
        self,
        intersecting_edge,
        intersection_index,
        vec_to,
    ):
        """
        For a given direction return an edge segment that represents a right turn.

        Assuming that we were following an outer edge in the direction vec_to and that we ended up
        on the specified edge at a specified point of intersection, return the edge segment that is
        a right turn.

        intersecting_edge: an edge in self._sorted_edge_intersections that represents the edge to
            turn onto.
        intersection_index: the index in the intersecting_edge that gives the geomtypes.Vec3 point
            where the turn will take place.
        vec_to: the direction that was being followed until the turn.

        Return: a tuple with the following data:
            - an angle between (-pi, pi] where negative values indicate a right turn, positive
                value indicate a left turn and 0 indicates straight.
            - a vertex index in intersecting_edge that represents the next vertex
            - a geomtypes.Vec3 point for the next vertex.
        """
        # The vertex index in the list of intersections intersecting_edge
        no_of_points_on_try_edge = len(intersecting_edge)
        vertex = intersecting_edge[intersection_index]
        try_both = False
        if intersection_index == 0:
            # There is only one choice: follow this edge forward
            next_vertex_index = intersection_index + 1
        elif no_of_points_on_try_edge == 2:
            # There is only one choice: the other vertex, and in combination with the previous
            # if statement this can only be back
            next_vertex_index = intersection_index - 1
        elif intersection_index == no_of_points_on_try_edge - 1:
            # There is only one choice: back
            next_vertex_index = intersection_index - 1
        else:
            try_both = True

        if try_both:
            # Try following the edge in forward direction
            next_vertex_index = intersection_index + 1
            next_vertex = intersecting_edge[next_vertex_index]
            angle = self._from_intersection_get_angle(vec_to, vertex, next_vertex)
            if angle > 0:
                # The other angle is preferred
                next_vertex_index = intersection_index - 1
                next_vertex = intersecting_edge[next_vertex_index]
                angle = self._from_intersection_get_angle(vec_to, vertex, next_vertex)
        else:
            next_vertex = intersecting_edge[next_vertex_index]
            angle = self._from_intersection_get_angle(vec_to, vertex, next_vertex)

        return angle, next_vertex_index

    def _intersection_get_edges(self, current_data):
        """For a point of intersection on edge index return how to follow to next outer edge.

        Assuming you are following an outer edge from one point of intersection to the next, return
        the data of how to continue following the outer edges.

        current_data: a dictionary with the following data:
            edge_id: the ID value in self.sorted_edge_intersections for the current edge
            prev_vertex_i: the index in the intersections of edge_id that indicates from what vertex
                we were following the outer edge.
            vertex_i: the index in the intersections of edge_id that indicates towards which vertex
                we were following the outer edge.
            vertex: a geomtypes.Vec3 point representing vertex_i. In principle this parameter isn't
                needed, but the outer scope knows it already anyway.

        Return: a two tuple consisting of
            - the next edge ID in _sorted_edge_intersections
            - a tuple with indices of intersection. The first gives the index in the provided edge
                that gives the same vertex as current_data["vertex"], the second gives the index of
                the next vertex on that edge so that we are following the outer edge from that
                vertex.
        """
        edge_id = current_data["edge_id"]
        prev_vertex_index = current_data["prev_vertex_i"]
        vertex_index = current_data["vertex_i"]
        vertex = current_data["vertex"]
        next_edge_id = None
        # for debugging only:
        next_vertex = None

        edges = self.sorted_edge_intersections
        current_edge = edges[edge_id]
        vec_to = (current_edge[vertex_index] - current_edge[prev_vertex_index]).normalize()
        # Worst case we could try to follow this edge from this point on the edge
        # Get the direction we were following on the current edge:
        offset = vertex_index - prev_vertex_index
        if 0 < vertex_index + offset < len(current_edge):
            # If we can follow this edge in the same direction then the "turn" is 0.
            next_edge_id = edge_id
            prev_vertex_index = vertex_index
            next_vertex_index = vertex_index + offset
            angle = 0
            # for debugging only:
            next_vertex = current_edge[next_vertex_index]
        else:
            # we have come to the end, in that case follow another edge that ends up here
            next_vertex_index = None
            # find any smallest angle any (all angles are smaller than 360 degrees)
            angle = 2 * math.pi
        for key, val in edges.items():
            if not isinstance(key, tuple):
                continue
            if not (edge_id in key and val == vertex):
                continue

            # key is a tuple with two edge indices, which meet in vertex
            key_index = (key.index(edge_id) + 1) % 2
            intersecting_edge_index = key[key_index]
            intersecting_edge = edges[intersecting_edge_index]
            intersection_index = intersecting_edge.index(vertex)
            try_angle, try_next_index = self._intersecting_edge_turn_right(
                intersecting_edge,
                intersection_index,
                vec_to,
            )
            if try_angle < angle:
                next_edge_id = intersecting_edge_index
                prev_vertex_index = intersection_index
                next_vertex_index = try_next_index
                angle = try_angle
                # for debugging only:
                next_vertex = intersecting_edge[next_vertex_index]

        logging.debug("Turn: %.2f degrees to %s", 180 + angle * 180 / math.pi, next_vertex)
        assert next_edge_id is not None, "Unable to find next edge ID"
        return next_edge_id, (prev_vertex_index, next_vertex_index)

    @property
    def outline(self):
        """Get a face that includes the extra concave points for a concave polygon.

        The outline is obtained by taking right turns with respect to the normal only. If the result
        of the outline gives unexpected results, try using self.flip_normal.

        The resulting polygon will be one that follows the outer edges and will not have any holes,
        i.e. any edges that end up inside the circumference will be filtered out.

        Suggested usage is :
            with geomtypes.FloatHandler(precision):
                extended_face = face.outline
        """
        # 1. take the first vertex, and follow first edge in positive direction
        edges = self.sorted_edge_intersections
        # 2. find intersections with other edges and add the one closest to the vertex
        new_vs = [self.vs[0]]
        next_edge_id = 0  # index in sorted edge intersections
        prev_vertex_index = 0  # index in next_edge (in edge intersections)
        next_vertex_index = 1  # index in next_edge (in edge intersections)
        next_vertex = edges[next_edge_id][next_vertex_index]
        # To prevent hanging loop (each edge can have max 2 extra vertices)
        max_loop_count = 3 * len(self)
        count = 0
        while next_vertex != new_vs[0]:
            count += 1
            if count > max_loop_count:
                logging.error("exiting loop to prevent hanging")
                break
            new_vs.append(next_vertex)
            # 3. switch over to intersecting edge(s) to find a smallest (positive) angle
            current_data = {
                "edge_id": next_edge_id,
                "prev_vertex_i": prev_vertex_index,
                "vertex_i": next_vertex_index,
                "vertex": next_vertex,
            }
            next_edge_id, vertex_indices = self._intersection_get_edges(current_data)
            prev_vertex_index, next_vertex_index = vertex_indices
            next_vertex = edges[next_edge_id][next_vertex_index]
            # 5. repeat from 3 until original vertex is met.

        return Face(new_vs)

    @property
    def first_vec(self):
        """The normalised vector from the gravity point to the first vertex."""
        if self._first_vec is None:
            base_vec = self.vs[0] - self.gravity
            self._first_vec = base_vec.normalize()
        return self._first_vec

    def flip_normal(self):
        """Flip existing normal."""
        # make sure both self._normal and self.normal_n are set with the same sign
        normalised = self.normal_n
        self._normal = -self.normal
        self._normal_n = -normalised

    # since there is an extra parameter this isn't a property

    @property
    def normal(self):
        """Return the normal of the first vertices.

        The normal isn't normalised. Only the first vertices of the face are used.
        """
        if self._normal is None:
            self._normal = vec(0, 0, 0)
            for i in range(1, len(self)):
                self._normal = self.first_vec.cross((self.vs[i] - self.gravity).normalize())
                # E.g. this happens is vs[0] = -vs[i]
                if self._normal != vec(0, 0, 0):
                    break
        return self._normal

    @property
    def normal_n(self):
        """Return the normalised normal of the triangle."""
        if self._normal_n is None:
            try:
                self._normal_n = self.normal.normalize()
            except ZeroDivisionError:
                assert self._normal_n is not None, "Error getting normalised normal"
        return self._normal_n


class Triangle(Face):
    """Model a triangle in 3D space."""

    def __init__(self, v0, v1, v2):
        super().__init__([v0, v1, v2])


class PlaneFromNormal:
    """Create a plane from a normal and one known point

    The plane class will contain the fields 'normal' expressing the normalised norm
    and a 'D' such that for a point P in the plane 'D' = -normal.P, i.e.
    normal_x x + normal_y y + normal_z z + D = 0 is the equation of the plane.
    """

    def __init__(self, normal, point):
        """
        Initialise object

        normal: a geomtypes.Vec object of dimension 3 specifying the normal of the plane.
        point: a geomtypes.Vec object of dimension 3 specifying a point in the plane.
        """
        self.normal = normal
        self.D = geomtypes.RoundedFloat(-self.normal * geomtypes.Vec3(point))

    def intersect_with_plane(self, plane):
        """Calculates the intersections of 2 planes.

        If the planes are parallel None is returned (even if the planes define
        the same plane) otherwise a line is returned.
        """
        if plane is None:
            return None
        n0 = self.normal
        n1 = plane.normal
        if n0 in (n1, -n1):
            return None
        v = n0.cross(n1)
        # v = v.normalise()
        # for to_postscript self.normal == [0, 0, 1]; handle more efficiently.
        if n0 == geomtypes.Vec([0, 0, 1]):
            # simplified situation from below:
            z = -self.D
            mat = geomtypes.Mat([geomtypes.Vec(n1[0:2]), geomtypes.Vec(v[0:2])])
            q = mat.solve(geomtypes.Vec([-plane.D - n1[2] * z, -v[2] * z]))
            q = geomtypes.Vec([q[0], q[1], z])
        else:
            # See bottom of page 86 of Maths for 3D Game Programming.
            mat = geomtypes.Mat([n0, n1, v])
            q = mat.solve(geomtypes.Vec([-self.D, -plane.D, 0]))
        return Line3D(q, v=v)

    def intersect_with_line(self, line: Line3D):
        """Calculate the intersection of a line with the current plane.

        line: a Line object
        """
        dot = self.normal * line.v
        if dot == 0:
            raise ValueError("The line is parallel to the plabe")
        t = -(self.normal * line.p0 + self.D) / dot
        return line.get_point(t)

    def is_in_plane(self, point):
        """Return whether point 'point' is in the plane

        Use geomtypes.FloatHandler(precision) to set precision.

        point: a 3D list with x, y, and z coordinates
        """
        total = 0
        for i in range(3):
            total += self.normal[i] * point[i]
        return total + self.D == 0

    def __eq__(self, plane):
        """Return True if the planes define the same one."""
        return (self.normal == plane.normal and self.D == plane.D) or (
            self.normal == -plane.normal and self.D == -plane.D
        )

    def __repr__(self):
        return "{} x + {} y + {} z + {} = 0".format(  # pylint: disable=consider-using-f-string
            geomtypes.RoundedFloat(self.normal[0]),
            geomtypes.RoundedFloat(self.normal[1]),
            geomtypes.RoundedFloat(self.normal[2]),
            self.D,
        )


class Plane(PlaneFromNormal):
    """Create a plane from 3 points in the plane.

    The points should be unique.
    """

    def __init__(self, p0, p1, p2):
        assert not p0 == p1, f"\n  p0 = {p0},\n  p1 = {p1}"
        assert not p0 == p2, f"\n  p0 = {p0},\n  p2 = {p2}"
        assert not p1 == p2, f"\n  p1 = {p1},\n  p2 = {p2}"
        super().__init__(self._norm(p0, p1, p2), p0)

    @staticmethod
    def _norm(p0, p1, p2):
        """calculate the normalised plane normal"""
        v1 = geomtypes.Vec3(p0) - geomtypes.Vec3(p1)
        v2 = geomtypes.Vec3(p0) - geomtypes.Vec3(p2)
        cross = v1.cross(v2)
        if geomtypes.FloatHandler.eq(cross.norm(), 0):
            raise ValueError("Points are on one line")
        result = v1.cross(v2).normalize()
        return result


TRI_CW = 1  # clockwise triangle vertices to get outer normal
TRI_CCW = 2  # counter-clockwise triangle vertices to get outer normal
TRI_OUT = 3  # the normal pointing away from the origin is the normal
TRI_IN = 4  # the normal pointing towards from the origin is the normal


class SimpleShape(base.Orbitit):
    """
    This class decribes a simple 3D object consisting of faces and edges.

    Attributes:
    shape_colors: same as the colors parameter in __init__, see that method.
    """

    normal_direction = TRI_OUT

    def __init__(
        self,
        vs,
        fs,
        es=None,
        ns=None,
        colors=None,
        name="SimpleShape",
        orientation=None,
    ):
        """
        vs: the vertices in the 3D object: an array of 3 dimension arrays, which
            are the coordinates of the vertices.
        fs: an array of faces. Each face is an array of vertex indices, in the
            order in which the vertices appear in the face.
        es: optional parameter edges. An array of edges. Each edges is 2
            dimensional array that contain the vertex indices of the edge.
        ns: optional array of normals (per vertex) This value might be [] in
            which case the normalised vertices are used. If the value is set it
            is used by gl_draw
        colors: A tuple that defines the colour of the faces. The tuple consists
                of the following two items:
                0. colour definitions:
                   defines the colours used in the shape. It should contain at
                   least one colour definition. Each colour is a 3 dimensional
                   array containing the rgb value between 0 and 1.
                1. colour index per face:
                   An array of colour indices. It specifies for each face with
                   index 'i' in fs which colour index from the parameter color
                   is used for this face.  If empty then colors[0][0] shall be
                   used for each face.
                Note the object may update these.
        name: A string expressing the name. This name is used e.g. when
            exporting to other formats, like PS.
        orientation: orientation of the base shape. This is an isometry operation.
        """
        self._edges = {}
        if not es:
            es = []
        if not ns:
            ns = []
        self.fs = []  # just initialise, will be set properly in face_props
        self.vs = []  # just initialise, will be set properly in vertex_props
        self.es = []  # just initialise, will be set properly in edge_props
        self.dimension = 3
        self.face_normals = []
        self.generate_normals = True
        self._shape_colors = [[], []]
        self.no_of_colors = 0
        self.name = name
        # For four below, see create_vertex_normals
        self.normal_per_vertex = []
        self.vertex_per_normal = []
        self.triangulated_faces_n_index = []
        self.edges_n_index = []
        self.face_normals_up_to_date = False
        self.face_normals_normalised = None
        self.gl_initialised = False
        self.gl = Fields()
        self.gl.sphere = None
        self.gl.vertex_radius = -1
        self.gl.vertex_display_radius = -1
        self.gl.vertex_col = [255, 255, 200]
        self.gl.vertex_highlights = {}
        self.gl.highlight_spheres = {}
        self.gl.update_vertices = True
        self.gl.sphere_vertices = False
        self.gl.edge_radius = -1
        self.gl.edge_col = [25, 25, 25]
        self.gl.cylindrical_edges = False
        self.gl.cyl = None
        self.gl.draw_faces = True
        self.gl.force_set_vs = False
        self.saved_ns = None
        self.saved_vs = None
        self.spheres_radii = Fields()
        self.spheres_radii.precision = 12
        self.spheres_radii.circumscribed = 0
        self.spheres_radii.mid = 0
        self.spheres_radii.inscribed = 0
        self.len_to_edge = {}
        self.fs_gravity = []
        self.equal_colored_fs = []
        self.no_of_fs = 0
        # This is save so heirs can still use repr_dict from this class
        self.json_class = SimpleShape
        self.gl.force_set_vs = (
            False  # set to true if a scene contains more than 1 shape
        )
        if not colors or not colors[0]:
            if fs:
                colors = (
                    color_palette.STD_COLORS[:],
                    [],
                )
            else:
                colors = ([rgb.gray95[:]], [])
        self.zoom_factor = 1.0
        self.vertex_props = {"vs": vs, "ns": ns, "radius": -1.0}
        self.edge_props = {"es": es, "draw_edges": True}
        self.face_props = {"fs": fs, "colors": colors}
        if orientation:
            self.orientation = orientation
            if not orientation.is_opposite():
                self.normal_direction = TRI_IN
        else:
            self.orientation = geomtypes.E

    def __repr__(self):
        # s = indent.Str('%s(\n' % base.find_module_class_name(self.__class__, __name__))
        s = indent.Str("SimpleShape(\n")
        s = s.add_incr_line("vs=[")
        s.incr()
        try:
            s = s.glue_line(
                ",\n".join(indent.Str(repr(v)).reindent(s.indent) for v in self.vs)
            )
        except AttributeError:
            logging.error("Are you sure the vertices are all of type geomtypes.Vec3?")
            raise
        s = s.add_decr_line("],")
        s = s.add_line("fs=[")
        s.incr()
        s = s.glue_line(
            ",\n".join(indent.Str(repr(f)).reindent(s.indent) for f in self.fs)
        )
        s = s.add_decr_line("],")
        s = s.add_line(f"es={self.es},")
        s = s.add_line(f"colors={self._shape_colors},")
        s = s.add_line(f'name="{self.name}"')
        s = s.add_decr_line(")")
        if __name__ != "__main__":
            s = s.insert(f"{__name__}.")
        return s

    @property
    def repr_dict(self):
        """Return a short representation of the object.

        Only essential parts are saved. E.g. orientation isn't essential here.
        """
        return {
            "class": base.class_to_json[self.json_class],
            "data": {
                "name": self.name,
                "vs": self.vs,
                "fs": self.fs,
                "cols": self._shape_colors[0],
                "face_cols": self._shape_colors[1],
            },
        }

    @classmethod
    def from_dict_data(cls, data):
        """Create object from a dictionary created by repr_dict."""
        # older version used a float between 0 and 1
        if isinstance(data["cols"][0][0], float):
            data["cols"] = [[int(chn * 255) for chn in d] for d in data["cols"]]
        return cls(
            [geomtypes.Vec3(v) for v in data["vs"]],
            data["fs"],
            colors=(data["cols"], data["face_cols"]),
            name=data["name"],
        )

    def save_file(self, fd):
        """
        Save a shape in a file descriptor

        The caller still need to close the filde descriptor afterwards
        """
        save_file(fd, self)

    @property
    def simple_shape(self):
        """To be compatible: derivatives of this class will have this property

        Some classes that inherit from this class need to implement self.
        Implement here to be compatible.
        """
        return self

    def filter_faces(self, keep_one=True):
        """Remove faces using the same vertices (independent of their colour)

        keep_one: of the faces with duplicates keep at least one.
        """
        v_props = self.vertex_props
        f_props = self.face_props
        fs = f_props["fs"]
        org_cols = f_props["colors"]
        d = {}
        for i, face in enumerate(fs):
            face_cp = face[:]
            face_cp.sort()
            try:
                d[tuple(face_cp)].append(i)
            except KeyError:
                d[tuple(face_cp)] = [i]

        new_fs = []
        col_idx = []
        if keep_one:
            for i in d.values():
                new_fs.append(fs[i[0]])
                col_idx.append(org_cols[1][i[0]])
        else:
            for i in d.values():
                if len(i) == 1:
                    new_fs.append(fs[i[0]])
                    col_idx.append(org_cols[1][i[0]])
        new_cols = (copy.deepcopy(org_cols[0]), col_idx)
        shape = SimpleShape([], [], [])
        shape.vertex_props = v_props
        f_props["fs"] = new_fs
        f_props["colors"] = new_cols
        shape.face_props = f_props
        return shape

    def clean_shape(self, precision):
        """Return a new shape for which vertices are merged and degenerated faces are deleted.

        The shape will not have any edges.

        precision: number of decimals to consider when deciding whether two floating point numbers
            are equal.
        """
        v_props = self.vertex_props
        f_props = self.face_props
        vs_copied = copy.deepcopy(v_props["vs"])
        fs_copied = copy.deepcopy(f_props["fs"])
        with geomtypes.FloatHandler(precision):
            glue.mergeVs(vs_copied, fs_copied, precision)
        # this may result on less faces, which breaks the colours!
        # TODO either update the colors immediately or return an array with
        # deleted face indices.
        glue.clean_up_vs_fs(vs_copied, fs_copied)
        v_props["vs"] = vs_copied
        f_props["fs"] = fs_copied
        shape = SimpleShape([], [], [])
        shape.vertex_props = v_props
        shape.face_props = f_props
        return shape

    @property
    def vertex_props(self):
        """
        Return the current vertex properties

        Returned is a dictionary with the keywords vs, radius, display_radius, color and ns.
        vs: an array of vertices.
        radius: If > 0.0 draw vertices as spheres with the specified colour. If
                no spheres are required (for preformance reasons) set the radius
                to a value <= 0.0.
        display_radius: the last positive radius configured for vertex spheres.
        color: optional array with 3 rgb values between 0 and 255.
        ns: an array of normals (per vertex) This value might be None if the
            value is not set. If the value is set it is used by gl_draw
        """
        return {
            "vs": self.vs,
            "radius": self.gl.vertex_radius,
            "display_radius": self.gl.vertex_display_radius,
            "color": self.gl.vertex_col,
            "ns": self.ns,
        }

    @vertex_props.setter
    def vertex_props(self, props):
        """
        Set the vertices and how/whether vertices are drawn in OpenGL.

        Accepted are the optional (keys) parameters:
        - vs,
        - radius,
        - display_radius,
        - color.
        - ns.
        See getter for the explanation of the keys.
        """
        if props:
            if "vs" in props and props["vs"] is not None:
                self.vs = [geomtypes.Vec3(v) for v in props["vs"]]
                self.vertex_range = range(len(self.vs))
                self.gl.update_vertices = True
                self.face_normals_up_to_date = False
            if "ns" in props and props["ns"] is not None:
                self.ns = props["ns"]
            if "radius" in props and props["radius"] is not None:
                self.gl.vertex_radius = props["radius"]
                self.gl.sphere_vertices = props["radius"] > 0.0
                if self.gl.sphere_vertices:
                    self.gl.vertex_display_radius = props["radius"]
                    if self.gl.sphere is not None:
                        del self.gl.sphere
                    self.gl.sphere = Scenes3D.VSphere(radius=props["radius"])
            if "display_radius" in props and props["display_radius"] is not None:
                self.gl.vertex_display_radius = props["display_radius"]
            if "color" in props and props["color"] is not None:
                if props["color"]:
                    assert isinstance(
                        props["color"][0], int
                    ), "Oops: old float format, use int up to 255 now"
                self.gl.vertex_col = props["color"]
            if "highlights" in props and props["highlights"] is not None:
                highlights = props["highlights"]
                for vertex_index in highlights:
                    if vertex_index < 0 or vertex_index >= len(self.vs):
                        raise IndexError(f"Invalid highlighted vertex {vertex_index}")
                if highlights and max(
                    self.gl.vertex_radius, self.gl.vertex_display_radius
                ) <= 0:
                    raise ValueError(
                        "Highlighted vertices require a positive display radius"
                    )
                self.gl.vertex_highlights = dict(highlights)

    def gl_force_set_vs(self, do):
        """
        Force to set the vertices in OpenGL, independently on the updated vertices flag.

        Normally the vertices in OpenGL are only reprogrammed if the vertices were updated, but
        setting this flag will always reprogram the vertices.
        """
        self.gl.force_set_vs = do

    @property
    def edge_props(self):
        """
        Return the current edge properties

        Returned is a dictionary with the keywords es, radius, color, draw_edges
        es: a qD array of edges, where i and j in edge [ .., i, j,.. ] are
            indices in vs.
        radius: If > 0.0 draw vertices as cylinders with the specified colour.
                If no cylinders are required (for preformance reasons) set the
                radius to a value <= 0.0 and the edges will be drawn as lines,
                using glPolygonOffset.
        color: array with 3 rgb values between 0 and 1.
        draw_edges: settings that expresses whether the edges should be drawn at all.
        """
        return {
            "es": self.es,
            "radius": self.gl.edge_radius,
            "color": self.gl.edge_col,
            "draw_edges": self.gl.draw_edges,
        }

    @edge_props.setter
    def edge_props(self, props):
        """
        Specify the edges and set how they are drawn in OpenGL.

        Accepted is a dictionary with the following optional keys:
          - es,
          - radius,
          - color,
          - draw_edges.
        """
        if props:
            if "es" in props and props["es"] is not None:
                self.es = props["es"]
            if "radius" in props and props["radius"] is not None:
                self.gl.edge_radius = props["radius"]
                self.gl.cylindrical_edges = props["radius"] > 0.0
                if self.gl.cylindrical_edges:
                    if self.gl.cyl is not None:
                        del self.gl.cyl
                    self.gl.cyl = Scenes3D.P2PCylinder(radius=props["radius"])
            if "color" in props and props["color"] is not None:
                if props["color"]:
                    assert isinstance(
                        props["color"][0], int
                    ), "Oops: old float format, use int up to 255 now"
                self.gl.edge_col = props["color"]
            if "draw_edges" in props and props["draw_edges"] is not None:
                self.gl.draw_edges = props["draw_edges"]

    def check_proper_edges(self, restrict=False, regen_edges=True):
        """Check wether this is a proper polyhedron with regards to edges.

        A proper polyhedron will not have loose edges, i.e. edges that is only shared by one face.
        According to Grünbaum it is okay to have edges sharing space, as long as the edges are
        considered to be distinct. Here this is converted to the requirement that edges should be
        shared by an even amount of faces.

        restrict: if set to True, then edges can only be shared by exactly 2 faces.
        regen_edges: if True then edges will be regenerated from the vertex and face arrays.

        return: return True if all edges are proper. False otherwise.
        """
        if regen_edges:
            self.regen_edges()

        proper = True
        for edge, shared_with in self._edges.items():
            no_of_faces = len(shared_with)
            if not restrict:
                if no_of_faces % 2 != 0:
                    proper = False
                    logging.warning("Edge %s shared by odd amount (%d) of faces", edge, no_of_faces)
                    for face in shared_with:
                        logging.debug(" - face no. %d, edge no. %d", face[0], face[1])
            else:
                if no_of_faces != 2:
                    proper = False
                    logging.warning("Edge %s shared by %d", edge, no_of_faces)
                    for face in shared_with:
                        logging.debug(" - face no. %d, edge no. %d", face[0], face[1])
        return proper

    def regen_edges(self):
        """
        Recreates the edges in the 3D object by using an adges for every side of
        a face, i.e. all faces will be surrounded by edges.

        Edges will be filtered so that shared edges between faces,
        i.e. edges that have the same vertex index, only appear once.
        The creation of edges is not optimised and can take a long time.
        """
        # edge dictionary:
        # key: the edge, an ordered tuple of indices in self.vs
        # value: tuple of face index, and index inside the face
        edge_dict = {}

        self.es = []
        for face_i, face in enumerate(self.fs):
            no_of_vs = len(face)
            for e_i, v_i in enumerate(face):
                v_j = face[(e_i + 1) % no_of_vs]
                if v_i < v_j:
                    edge = (v_i, v_j)
                elif v_i > v_j:
                    # note: including edges of length 0
                    edge = (v_j, v_i)
                else:
                    # remove edges that connect the exact same vertex. If you want to use a vertex
                    # connecting the same point in space, use different vertices with the same
                    # coordinate and don't simplify the shape
                    continue
                try:
                    edge_dict[edge].append((face_i, e_i))
                except KeyError:
                    # New edge
                    edge_dict[edge] = [(face_i, e_i)]
                    self.es.extend(edge)

        self._edges = edge_dict

    @property
    def face_props(self):
        """
        Return the current face properties.

        Returned is a dictionary with the keywords fs, colors, and draw_faces.
        fs: Optional array of faces, that do not need to be triangular. It is a
            hierarchical array, ie it consists of sub-array, where each
            sub-array describes one face. Each n-sided face is desribed by n
            indices. Empty on default. Using triangular faces only gives a
            better performance.
            If fs is None, then the previous specified value will be used.
        colors: A tuple that defines the colour of the faces. The tuple consists
                of the following two items:
                0. colour definitions:
                   defines the colours used in the shape. It should contain at
                   least one colour definition. Each colour is a 3 dimensional
                   array containing the rgb value between 0 and 1.
                1. colour index per face:
                   An array of colour indices. It specifies for each face with
                   index 'i' in fs which colour index from the parameter color
                   is used for this face. If empty then colors[0][0] shall be
                   used for each face.
                   It should have the same length as fs (or the current faces if
                   fs not specified) otherwise the parameter is ignored and the
                   face colors are set by some default algorithm.
        draw_faces: settings that expresses whether the faces should be drawn.
        """
        return {
            "fs": self.fs,
            "colors": self._shape_colors,
            "draw_faces": self.draw_faces,
        }

    @face_props.setter
    def face_props(self, props):
        """
        Define the properties of the faces.

        Send in an dictionary with the following keys:
          - fs,
          - colors,
          - draw_faces.
        See getter for the explanation of the keys.
        """
        if props:
            if "fs" in props and props["fs"] is not None:
                self._set_faces(props["fs"])
            if "colors" in props and props["colors"] is not None:
                self.shape_colors = props["colors"]
            self._divide_col()
            if "draw_faces" in props and props["draw_faces"] is not None:
                self.draw_faces = props["draw_faces"]

    @staticmethod
    def triangulate(faces):
        """Divide faces into triangles

        The faces aren't triangulated so that the triangles cover the same area. This is mainly done
        to use the stencil buffer for concave polygons.

        return: a new list with faces, but each face is replaced with one list with vertex indices,
        which would form triangles if they are grouped by three.
        """
        return [
            # i+1 before i, to keep clock-wise direction
            [t for i in range(1, len(f) - 1) for t in (f[0], f[i + 1], f[i])]
            for f in faces
        ]

    def faces_updated(self):
        """Call this method when faces were updated without setting face_props

        E.g. when reverse_face is used or any other time the faces array is updated.
        """
        self.triangulated_faces_n_index = self.triangulate(self.fs)
        self.no_of_fs = len(self.fs)
        self.face_normals_up_to_date = False
        # if you autogenerate the vertex normal, using the faces, you need to
        # regenerate by setting self.gl.update_vertices
        self.gl.update_vertices = self.generate_normals

    def _set_faces(self, fs):
        """
        Define the shape faces

        fs: same as in face_props.
        """
        for f in fs:
            assert len(f) > 2, "A face should have at least 3 vertices"
        self.fs = fs
        self.faces_updated()

    @property
    def shape_colors(self):
        """Get the color data for this shape (see colors @ __init__)."""
        return self._shape_colors

    @shape_colors.setter
    def shape_colors(self, colors):
        """Set the face colours.

        colors: same as in __init__.
        """
        if colors[0] is not None:
            col_defs = colors[0]
        else:
            col_defs = tuple(self._shape_colors[0])
        if colors[1] is not None:
            face_cols = colors[1]
        else:
            face_cols = tuple(self._shape_colors[1])

        self._shape_colors = (col_defs, face_cols)
        self.no_of_cols = len(col_defs)
        self.col_range = range(self.no_of_cols)
        self._divide_col()
        assert self.no_of_cols > 0, f"Empty col_defs: {col_defs}"

        self.clean_up_colors()

    def clean_up_colors(self):
        """Remove unused colours and remove duplicates

        This will update
            - self.shape_colors
            - self.equal_colored_fs
            - self.no_of_cols
            - self.col_range
        """
        col_defs = self._shape_colors[0]
        face_cols = self._shape_colors[1]

        # Build all from scratch
        new_col_defs = []
        new_face_cols = []

        # Index is the same a colour index in col_defs
        # The list at that index gives all face indices with that colour.
        self.equal_colored_fs = []

        for face_i, col_i in enumerate(face_cols):
            col = col_defs[col_i]
            if col in new_col_defs:
                new_col_i = new_col_defs.index(col)
                self.equal_colored_fs[new_col_i].append(face_i)
            else:
                new_col_i = len(new_col_defs)
                new_col_defs.append(col)
                self.equal_colored_fs.append([face_i])
            new_face_cols.append(new_col_i)

        self._shape_colors = (tuple(new_col_defs), tuple(new_face_cols))
        self.no_of_cols = len(new_col_defs)
        self.col_range = range(self.no_of_cols)

    def update_face_with_col(self, face_i, new_col):
        """Update the face with index 'face_i' with the colour 'new_col'

        face_i: index of the face
        new_col: new RGB colour for the face to use
        """
        col_defs = list(self.shape_colors[0])
        face_cols = list(self.shape_colors[1])

        # update colour
        if new_col in col_defs:
            new_col_i = col_defs.index(new_col)
        else:
            new_col_i = len(col_defs)
            col_defs.append(new_col)
        face_cols[face_i] = new_col_i
        # This is needed since shape.shape_colors is not just an attribute, it is a setter
        self.shape_colors = (col_defs, face_cols)

    def remove_faces(self, indices):
        """Remove all faces with the specified indices"""
        fs = [face for i, face in enumerate(self.fs) if i not in indices]
        # Also remove these faces from face_colors
        face_colors = [
            col_i for i, col_i in enumerate(self._shape_colors[1]) if i not in indices
        ]
        self._shape_colors = (self._shape_colors[0], face_colors)
        self.clean_up_colors()
        self._set_faces(fs)

    def reverse_face(self, face_i):
        """Use reverse order for the face with face index face_i"""
        self.fs[face_i].reverse()

    @property
    def draw_faces(self):
        """Return whether the shape faces are drawn by OpenGL."""
        return self.gl.draw_faces

    @draw_faces.setter
    def draw_faces(self, draw):
        """
        Set whether the faces need to be drawn in gl_draw (or not).

        draw: optional argument that is True by default. Set to False to
              disable drawing of the faces.
        """
        self.gl.draw_faces = draw

    def generate_face_normal(self, f, normalise):
        """For the specified face return a face normal.

        f: the face (a list of vertex indices). Must at least contain 3 vertices.
        normalise: boolean stating whether to mormalise the normal

        The normal with point inwards of outwards depending on whether self.normal_direction is set
        to TRI_IN or TRI_OUT

        return: the normal
        """
        length = len(f)
        assert length > 2, "An face should at least have 2 vertices"
        normal = Triangle(self.vs[f[0]], self.vs[f[1]], self.vs[f[2]]).normal_n
        if self.normal_direction in (TRI_OUT, TRI_IN):
            v0 = geomtypes.Vec3(self.vs[f[0]])
            outwards = v0.norm() < (v0 + normal).norm()
            if (outwards and self.normal_direction == TRI_IN) or (
                not outwards and self.normal_direction == TRI_OUT
            ):
                normal = -normal
        if normalise:
            return normal.normalise()
        return normal

    def create_face_normals(self, normalise):
        """Create face normals and save in self.

        normalise: boolean stating whether to normalise the normals.

        return: none
        """
        if (
            not self.face_normals_up_to_date
            or self.face_normals_normalised != normalise
        ):
            self.face_normals = [
                self.generate_face_normal(f, normalise) for f in self.fs
            ]
            self.face_normals_up_to_date = True
            self.face_normals_normalised = normalise

    def create_vertex_normals(self, normalise, vs=None):
        """Create vertex normals and save in self.

        vs: and array with vertices to create normals for. Is not set, then self.vs is used.
        normalise: boolean stating whether to normalise the normals (refers mainly to edges).

        It will create the following attributes:
        normal_per_vertex: contains the normal per each vertex per face and vertex. The vertex
            normal for a face is the same as the face normal. The vertex normal for an edge is the
            vertex pointer. It relates to vertex_per_normal by using the same index.
        vertex_per_normal: contains the vertices per face and edge. It relates to normal_per_vertex
            by using the same index
        triangulated_faces_n_index: The faces triangulated. Each face is a list of triplets, one for
            each triangle. These triangles are supposed to be used with the stencil buffer. The
            indices of these faces refer to vertex_per_normal / normal_per_vertex and not to vs. The
            former contains one vertex for each face and one for the edges.
        edges_n_index: contains the edge indices where the indices aren't referring to self.es, but
            to vertex_per_normal / normal_per_vertex

        return: none
        """
        if vs is None:
            vs = self.vs
        self.create_face_normals(normalise)
        # only use a vertex once, since the normal can be different
        self.vertex_per_normal = []
        self.normal_per_vertex = []
        for face, normal in zip(self.fs, self.face_normals):
            self.normal_per_vertex.extend([normal for vi in face])
            self.vertex_per_normal.extend([geomtypes.Vec3(vs[vi][0:3]) for vi in face])
        counter = -1

        def inc():
            nonlocal counter
            counter += 1
            return counter

        face_per_normal_idx = [[inc() for i in face] for face in self.fs]
        self.triangulated_faces_n_index = self.triangulate(face_per_normal_idx)
        # Now for the edge vertices. Note that edge vertices aren't necessarily
        # part of the face vertices.
        edge_idx_offset = len(self.vertex_per_normal)
        self.vertex_per_normal.extend(vs)
        if normalise:
            for v in vs:
                self.normal_per_vertex.append(v.normalize())
        else:
            for v in vs:
                self.normal_per_vertex.append(v)
        self.edges_n_index = [old_v_idx + edge_idx_offset for old_v_idx in self.es]

    def create_edge_lengths(self, precision=12):
        """For each edge calculate the edge length.

        The edge lengths are save in a dictionary which is returned and also saved in
        self.len_to_edge. The dictionary maps different lengths (keys) onto edges; two-tuples
        consisting of two ordered vertex indices (values). returned.
        """
        len_to_edge = {}
        for ei in len(self.es):
            vi0 = self.es[ei]
            vi1 = self.es[ei + 1]
            if vi0 < vi1:
                t = (vi0, vi1)
            else:
                t = (vi1, vi0)
            length = (
                geomtypes.Vec3(self.vs[vi1]) - geomtypes.Vec3(self.vs[vi0])
            ).norm()
            length = round(length, precision)
            try:
                len_to_edge[length].append(t)
            except KeyError:
                len_to_edge[length] = [t]
        self.len_to_edge = len_to_edge
        return len_to_edge

    def _get_dihedral_angles(self, precision=12):
        """Get all different dihedral angles.

        precision: number of decimals to take into account to interpret as unique angle

        return: a dictionary where the keys are the unique dihedral angles and the values are a list
        of edges, where each edge is a tuple with a pair of vertex indices.
        """
        self.create_face_normals(normalise=False)
        dihedral_to_edge = {}  # the result
        no_of_faces = len(self.fs)

        def add_dihedral_angle(face_idx, chk_face, cfi, edge, v0_chk_face_idx):
            """Add one dihedral angle to the global dihedral_to_edge

            face_idx: the index of the face under investigation
            chk_face: the face we are checking against holding a list of vertex indices
            cfi: the index of chk_face in the list of faces
            edge: an edge consisting of a pair vertex indices (in a tuple). The dihedral angle for
                this face will be added.
            v0_chk_face_idx: index of edge[0] in chk_face.

            return: None.
            """
            v0_idx, v1_idx = edge
            i_prev = v0_chk_face_idx - 1
            if i_prev < 0:
                i_prev = len(chk_face) - 1
            i_next = v0_chk_face_idx + 1
            if i_next >= len(chk_face):
                i_next = 0
            # if the vertex v0_idx - v1_idx is part of chk_face
            if v1_idx in (chk_face[i_prev], chk_face[i_next]):
                # found: add the angle and edge to dihedral_to_edge
                if v0_idx < v1_idx:
                    t = (v0_idx, v1_idx)
                else:
                    t = (v1_idx, v0_idx)
                angle = math.pi - self.face_normals[face_idx].angle(
                    self.face_normals[cfi]
                )
                angle = round(angle, precision)
                try:
                    dihedral_to_edge[angle].append(t)
                except KeyError:
                    dihedral_to_edge[angle] = [t]

        for face_idx, face in enumerate(self.fs):
            no_of_indices = len(face)
            for edge in [
                (v_idx, face[(i + 1) % no_of_indices]) for i, v_idx in enumerate(face)
            ]:
                for next_face_idx in range(face_idx + 1, no_of_faces):
                    chk_face = self.fs[next_face_idx]
                    try:
                        i = chk_face.index(edge[0])
                    except ValueError:
                        i = -1
                    if i >= 0:
                        add_dihedral_angle(face_idx, chk_face, next_face_idx, edge, i)
        return dihedral_to_edge

    def _divide_col(self):
        """
        Divide the specified colours over the faces.

        This function wraps the divide_col function and handles the trivial
        cases for which there is only one colour of for which there are more
        colours than faces. These trivial cases do not need to be implemented by
        every descendent.
        """
        if len(self._shape_colors[1]) != self.no_of_fs:
            if self.no_of_cols == 1:
                self._shape_colors = (
                    self._shape_colors[0],
                    [0 for i in range(self.no_of_fs)],
                )
            elif self.no_of_cols and self.no_of_cols < self.no_of_fs:
                self.divide_col()
            else:
                self._shape_colors = (self._shape_colors[0], list(range(self.no_of_fs)))
            assert len(self._shape_colors[1]) == self.no_of_fs
        # generate an array with equal coloured faces:
        # Index is the same a colour index in col_defs
        # The list at that index gives all face indices with that colour.
        self.equal_colored_fs = [[] for col in range(self.no_of_cols)]
        for i in range(self.no_of_fs):
            self.equal_colored_fs[self._shape_colors[1][i]].append(i)

    def divide_col(self):
        """
        Divide the specified colours over the isometries.

        This function should actually be implemented by a descendent, so that
        the colours can be divided according to the symmetry. This function
        just repeats the colours until the length is long enough.
        The amount of colours should be less than the nr of isomentries.
        """
        div = self.no_of_fs // self.no_of_cols
        mod = self.no_of_fs % self.no_of_cols
        face_cols = []
        all_color_idx = list(range(self.no_of_cols))
        for _ in range(div):
            face_cols.extend(all_color_idx)
        face_cols.extend(list(range(mod)))
        self._shape_colors = (self._shape_colors[0], face_cols)

    def translate(self, trans):
        """Translate the model using the specified 3D vector."""
        self.vs = [geomtypes.Vec3(trans) + v for v in self.vs]
        self.gl.update_vertices = True

    def transform(self, trans):
        """Transform the model using the specified instance of a geomtypes.Trans3 object."""
        self.vs = [trans * v for v in self.vs]
        self.gl.update_vertices = True

    def scale(self, factor):
        """Scale the vertices of the object."""
        self.vs = [factor * v for v in self.vs]
        self.gl.update_vertices = True

    def project_to_sphere(self, radius=1):
        """Project every vertex from the origin onto a sphere of ``radius``."""
        self.vertex_props = {"vs": _project_vertices_to_sphere(self.vs, radius)}

    def zoom(self, factor):
        """Use the specified factor to zoom in when drawing the 3D object.

        This is used for scaling polychora cells
        """
        self.zoom_factor = factor
        self.gl.update_vertices = True

    def calc_fs_gravity(self):
        """For each face calculate the gravity point

        The gravity point is saved in self.fs_gravity
        """
        self.fs_gravity = [
            reduce(lambda t, i: t + self.vs[i], f, vec(0, 0, 0)) / len(f)
            for f in self.fs
        ]

    @staticmethod
    def _face_edge_directions(faces):
        """Return counts and signed directions for each undirected mesh edge."""
        edge_directions = {}
        for face in faces:
            if len(face) < 3:
                continue
            for i, vertex in enumerate(face):
                next_vertex = face[(i + 1) % len(face)]
                edge = tuple(sorted((vertex, next_vertex)))
                count, direction = edge_directions.get(edge, (0, 0))
                edge_directions[edge] = (
                    count + 1,
                    direction + (1 if vertex < next_vertex else -1),
                )
        return edge_directions

    def _volume_centroid(self):
        """Calculate the volume centroid of a closed, consistently wound mesh."""
        edge_directions = self._face_edge_directions(self.fs)
        if not edge_directions or any(
            count != 2 or direction != 0
            for count, direction in edge_directions.values()
        ):
            raise ValueError("The core requires a closed, consistently oriented mesh")

        reference = reduce(lambda total, vertex: total + vertex, self.vs, vec(0, 0, 0))
        reference = reference / len(self.vs)
        scale = max(
            max(vertex[axis] for vertex in self.vs)
            - min(vertex[axis] for vertex in self.vs)
            for axis in range(3)
        )
        if scale == 0:
            raise ValueError("The core requires a polyhedron with non-zero extent")
        volume_sum = 0
        centroid_sum = vec(0, 0, 0)
        for face in self.fs:
            first = self.vs[face[0]] - reference
            for i in range(1, len(face) - 1):
                second = self.vs[face[i]] - reference
                third = self.vs[face[i + 1]] - reference
                signed_volume = first * second.cross(third)
                volume_sum += signed_volume
                centroid_sum += signed_volume * (first + second + third) / 4
        if abs(volume_sum) <= scale**3 * 1e-12:
            raise ValueError("The core requires a non-zero-volume polyhedron")
        return reference + centroid_sum / volume_sum

    @staticmethod
    def _project_face(face, vertices, normal):
        """Project a planar face into 2D by dropping its dominant normal axis."""
        axis = max(range(3), key=lambda i: abs(normal[i]))
        return [
            (vertices[index][(axis + 1) % 3], vertices[index][(axis + 2) % 3])
            for index in face
        ]

    @staticmethod
    def _project_point(point, normal):
        """Project one point into the same plane coordinates as _project_face."""
        axis = max(range(3), key=lambda i: abs(normal[i]))
        return point[(axis + 1) % 3], point[(axis + 2) % 3]

    @staticmethod
    def _point_in_polygon(point, polygon, tolerance):
        """Return whether a 2D point lies inside or on a polygon."""
        x, y = point
        inside = False
        for i, (x0, y0) in enumerate(polygon):
            x1, y1 = polygon[(i + 1) % len(polygon)]
            cross = (x - x0) * (y1 - y0) - (y - y0) * (x1 - x0)
            dot = (x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)
            edge_length_sq = (x1 - x0) ** 2 + (y1 - y0) ** 2
            if (
                abs(cross) <= tolerance
                and -tolerance <= dot <= edge_length_sq + tolerance
            ):
                return True
            if (y0 > y) != (y1 > y):
                crossing_x = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                if crossing_x > x:
                    inside = not inside
        return inside

    @staticmethod
    def _is_convex_face(polygon, tolerance):
        """Return whether a planar polygon has consistent non-zero turns."""
        turns = []
        for i, point in enumerate(polygon):
            next_point = polygon[(i + 1) % len(polygon)]
            after_next = polygon[(i + 2) % len(polygon)]
            turn = (next_point[0] - point[0]) * (
                after_next[1] - next_point[1]
            ) - (next_point[1] - point[1]) * (after_next[0] - next_point[0])
            if abs(turn) > tolerance:
                turns.append(turn)
        return bool(turns) and (
            all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns)
        )

    def _ray_face_intersection(
        self, origin, direction, polygon, plane, tolerance, area_tolerance
    ):
        """Return the first ray parameter intersecting a planar polygon, or None."""
        normal = plane.normal
        denominator = normal * direction
        if abs(denominator) <= tolerance:
            return None
        parameter = -(normal * origin + plane.D) / denominator
        parameter_tolerance = tolerance / direction.norm()
        if not parameter_tolerance < parameter <= 1 + parameter_tolerance:
            return None
        point = origin + parameter * direction
        projected_point = self._project_point(point, normal)
        if self._point_in_polygon(projected_point, polygon, area_tolerance):
            return parameter
        return None

    def get_core(self, centre=None):
        """Return the convex polyhedron bounded by the nearest visible convex faces.

        Closed indexed meshes use their volume centroid. For face soups or other
        unwelded meshes, the average of unique vertex positions is used instead.
        Supply ``centre`` to override either calculation. The source faces need not
        share vertex indices, but must be planar and convex to contribute.
        """
        if not self.vs or not self.fs:
            raise ValueError("The core requires a non-empty polyhedron")
        scale = max(
            max(vertex[axis] for vertex in self.vs)
            - min(vertex[axis] for vertex in self.vs)
            for axis in range(3)
        )
        if scale == 0:
            raise ValueError("The core requires a polyhedron with non-zero extent")
        coordinate_magnitude = max(
            abs(coordinate) for vertex in self.vs for coordinate in vertex
        )
        tolerance = max(scale * 1e-9, coordinate_magnitude * 1e-15)
        area_tolerance = tolerance * scale
        if centre is None:
            try:
                centre = self._volume_centroid()
            except ValueError:
                unique_vertices = {}
                for vertex in self.vs:
                    key = tuple(
                        round(float(coordinate) / tolerance) for coordinate in vertex
                    )
                    unique_vertices.setdefault(key, vertex)
                centre = reduce(
                    lambda total, vertex: total + vertex,
                    unique_vertices.values(),
                    vec(0, 0, 0),
                ) / len(unique_vertices)
        else:
            centre = geomtypes.Vec3(centre)

        face_data = []
        for face_index, face in enumerate(self.fs):
            if len(face) < 3:
                continue
            with geomtypes.FloatHandler(precision=14):
                plane = self._get_face_plane(self.vs, face)
            if plane is None or any(
                abs(plane.normal * self.vs[vertex] + plane.D) > tolerance
                for vertex in face
            ):
                raise ValueError("The core requires non-degenerate planar faces")
            polygon = self._project_face(face, self.vs, plane.normal)
            if self._is_convex_face(polygon, area_tolerance):
                face_data.append((face_index, face, plane, polygon))
        if not face_data:
            raise ValueError("The core requires at least one convex planar face")

        visible_planes = []
        for face_index, face, plane, polygon in face_data:
            target = reduce(
                lambda total, vertex: total + vertex,
                (self.vs[index] for index in face),
                vec(0, 0, 0),
            ) / len(face)
            direction = target - centre
            if direction.norm() <= tolerance:
                continue
            hits = []
            for hit_index, _, hit_plane, hit_polygon in face_data:
                parameter = self._ray_face_intersection(
                    centre,
                    direction,
                    hit_polygon,
                    hit_plane,
                    tolerance,
                    area_tolerance,
                )
                if parameter is not None:
                    hits.append((parameter, hit_index))
            if not hits:
                continue
            first_hit = min(parameter for parameter, _ in hits)
            parameter_tolerance = tolerance / direction.norm()
            if not any(
                hit_index == face_index
                and abs(parameter - first_hit) <= parameter_tolerance
                for parameter, hit_index in hits
            ):
                continue

            normal = plane.normal
            offset = plane.D
            if normal * centre + offset > 0:
                normal = -normal
                offset = -offset
            if abs(normal * centre + offset) <= tolerance:
                continue
            if any(
                (normal - old_normal).norm() <= 1e-9
                and abs(offset - old_offset) <= tolerance
                for old_normal, old_offset, _ in visible_planes
            ):
                continue
            visible_planes.append((normal, offset, face_index))

        if len(visible_planes) < 4:
            raise ValueError("Visible faces do not define a bounded convex core")

        core_vertices = []
        for first, second, third in combinations(visible_planes, 3):
            n0, d0, _ = first
            n1, d1, _ = second
            n2, d2, _ = third
            cross12 = n1.cross(n2)
            determinant = n0 * cross12
            if abs(determinant) <= 1e-10:
                continue
            point = (
                -d0 * cross12
                - d1 * n2.cross(n0)
                - d2 * n0.cross(n1)
            ) / determinant
            if any(
                normal * point + offset > tolerance
                for normal, offset, _ in visible_planes
            ):
                continue
            if not any((point - existing).norm() <= tolerance for existing in core_vertices):
                core_vertices.append(point)
        if len(core_vertices) < 4:
            raise ValueError("Visible faces do not define a bounded convex core")

        core_faces = []
        core_face_colors = []
        for normal, offset, face_index in visible_planes:
            on_plane = [
                index
                for index, vertex in enumerate(core_vertices)
                if abs(normal * vertex + offset) <= tolerance
            ]
            if len(on_plane) < 3:
                continue
            face_centre = reduce(
                lambda total, index: total + core_vertices[index],
                on_plane,
                vec(0, 0, 0),
            ) / len(on_plane)
            reference_axis = min(range(3), key=lambda axis: abs(normal[axis]))
            axis = [0, 0, 0]
            axis[reference_axis] = 1
            basis_u = normal.cross(geomtypes.Vec3(axis)).normalize()
            basis_v = normal.cross(basis_u).normalize()
            face = sorted(
                on_plane,
                key=lambda index: math.atan2(
                    (core_vertices[index] - face_centre) * basis_v,
                    (core_vertices[index] - face_centre) * basis_u,
                ),
            )
            core_faces.append(face)
            core_face_colors.append(self.shape_colors[1][face_index])

        if len(core_faces) < 4 or any(
            count != 2 or direction != 0
            for count, direction in self._face_edge_directions(core_faces).values()
        ):
            raise ValueError("Visible faces do not define a closed convex core")
        colors, _ = self.shape_colors
        core = SimpleShape(
            core_vertices,
            core_faces,
            colors=(colors, core_face_colors),
            name=f"core_of_{self.name}",
        )
        core.regen_edges()
        return core

    def calc_sphere_radii(self, precision=12):
        """Calculate the radii for the circumscribed, inscribed and mid sphere(s)"""
        # calculate the circumscribed spheres:
        self.spheres_radii.precision = precision
        s = {}
        for v in self.vs:
            r = round(v.norm(), precision)
            try:
                cnt = s[r]
            except KeyError:
                cnt = 0
            s[r] = cnt + 1
        self.spheres_radii.circumscribed = s
        s = {}
        for i in range(0, len(self.es), 2):
            v = (self.vs[self.es[i]] + self.vs[self.es[i + 1]]) / 2
            r = round(v.norm(), precision)
            try:
                cnt = s[r]
            except KeyError:
                cnt = 0
            s[r] = cnt + 1
        self.spheres_radii.mid = s
        s = {}
        self.calc_fs_gravity()
        for g in self.fs_gravity:
            r = round(g.norm(), precision)
            try:
                cnt = s[r]
            except KeyError:
                cnt = 0
            s[r] = cnt + 1
        self.spheres_radii.inscribed = s

    def gl_init(self):
        """
        Initialise OpenGL for specific shapes

        Enables a derivative to use some specific OpenGL settings needed for
        this shape. This function is called in gl_draw for the first time gl_draw
        is called.
        """
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)

        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glEnable(GL.GL_NORMALIZE)
        GL.glDisable(GL.GL_CULL_FACE)

        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_BLEND)

        self.gl_initialised = True

    def gl_draw(self):
        """wrap _gl_draw to be able to catch OpenGL errors"""
        if self.vs == []:
            return
        if not self.gl_initialised:
            self.gl_init()

        # Check if unity matrix?
        GL.glPushMatrix()

        try:
            self._gl_draw()
        except GL.OpenGL.error.Error:
            logging.error("OpenGL Error occurred. Did you define PYOPENGL_PLATFORM?")
        except:
            GL.glPopMatrix()
            raise

        GL.glPopMatrix()

    def _gl_draw(self):
        """
        Draw the base element according to the definition of the vs, es, fs and
        colour settings.

        Set self.vertex_props, and edge_props and face_props to specify how and whether to draw
        the vertices, edges and faces respectively.
        """
        GL.glMultMatrixd(self.orientation.glMatrix())
        if self.gl.update_vertices:
            # calculate the gravitational centre. Only calculate the vertices
            # that are used:
            if geomtypes.FloatHandler.eq(self.zoom_factor, 1.0):
                vs = self.vs
            else:
                v_usage = glue.getVUsageIn1D(self.vs, self.es)
                v_usage = glue.getVUsageIn2D(self.vs, self.fs, v_usage)
                g = vec(0, 0, 0)
                total = 0
                for v_idx in self.vertex_range:
                    g = g + v_usage[v_idx] * geomtypes.Vec3(self.vs[v_idx])
                    total += v_usage[v_idx]
                if total != 0:
                    g = g / total
                vs = [self.zoom_factor * (geomtypes.Vec3(v) - g) + g for v in self.vs]

            # At least on Ubuntu 8.04 conversion is not needed
            # On windows and Ubuntu 9.10 the vs cannot be an array of vec3...
            if not self.generate_normals:
                try:
                    if not gl_vertex_pointer(vs):
                        return
                    normals = self.ns
                except TypeError:
                    vs = [[v[0], v[1], v[2]] for v in vs]
                    logging.info("gl_draw: converting vs(ns); vec3 type not accepted")
                    if not gl_vertex_pointer(vs):
                        return
                    normals = [[v[0], v[1], v[2]] for v in self.ns]
                if normals != []:
                    assert len(normals) == len(
                        vs
                    ), "the normal vector array 'normals' should have as many normals as vertices."
                    gl_normal_pointer(normals)
                    self.saved_ns = normals
                else:
                    gl_normal_pointer(vs)
                    self.saved_ns = vs
            elif self.ns != [] and len(self.ns) == len(vs):
                try:
                    if not gl_vertex_pointer(vs):
                        return
                    normals = self.ns
                except TypeError:
                    vs = [[v[0], v[1], v[2]] for v in vs]
                    logging.info("gl_draw: converting vs(ns); vec3 type not accepted")
                    if not gl_vertex_pointer(vs):
                        return
                    normals = [[n[0], n[1], n[2]] for n in self.ns]
                gl_normal_pointer(normals)
                self.saved_ns = normals
            else:
                self.create_vertex_normals(True, vs)
                if self.vertex_per_normal:
                    if not gl_vertex_pointer(self.vertex_per_normal):
                        return
                gl_normal_pointer(self.normal_per_vertex)
                self.saved_ns = self.normal_per_vertex
                vs = self.vertex_per_normal
            self.gl.update_vertices = False
            self.saved_vs = vs
        else:
            if self.gl.force_set_vs:
                if not gl_vertex_pointer(self.saved_vs):
                    return
                gl_normal_pointer(self.saved_ns)
        # VERTICES
        if self.gl.sphere_vertices:
            GL.glColor(
                self.gl.vertex_col[0] / 255,
                self.gl.vertex_col[1] / 255,
                self.gl.vertex_col[2] / 255,
            )
            for i in self.vertex_range:
                if i not in self.gl.vertex_highlights:
                    self.gl.sphere.draw(self.vs[i])
        # EDGES
        if self.gl.draw_edges:
            if self.generate_normals and (
                self.ns == [] or len(self.ns) != len(self.vs)
            ):
                es = self.edges_n_index
                vs = self.vertex_per_normal
            else:
                es = self.es
                vs = self.vs
            GL.glColor(
                self.gl.edge_col[0] / 255,
                self.gl.edge_col[1] / 255,
                self.gl.edge_col[2] / 255,
            )
            if self.gl.cylindrical_edges:
                # draw edges as cylinders
                for i in range(0, len(self.es), 2):
                    self.gl.cyl.draw(v0=vs[es[i]], v1=vs[es[i + 1]])
            else:
                # draw edges as lines
                GL.glPolygonOffset(1.0, 3.0)
                GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                gl_draw_elements(GL.GL_LINES, es)
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)

        # FACES
        if self.gl.draw_faces:
            for col_idx in self.col_range:
                GL.glColor(*_color_to_gl(self._shape_colors[0][col_idx]))
                for face_idx in self.equal_colored_fs[col_idx]:
                    face_vertices = [self.vs[index] for index in self.fs[face_idx]]
                    if _is_self_intersecting_face(face_vertices):
                        _draw_tessellated_face(face_vertices)
                        continue
                    triangles = self.triangulated_faces_n_index[face_idx]
                    # Note triangles is a flat (ie 1D) array
                    if len(triangles) == 3:
                        gl_draw_elements(GL.GL_TRIANGLES, triangles)
                    else:
                        # TODO: This part belongs to a GLinit:
                        GL.glClearStencil(0)
                        stencil_bits = GL.glGetIntegerv(GL.GL_STENCIL_BITS)
                        assert (
                            stencil_bits > 0
                        ), "Only triangle faces are supported, since there is no stencil bit"
                        # << TODO: end part that belongs to a GLinit
                        GL.glClear(GL.GL_STENCIL_BUFFER_BIT)
                        # use stecil buffer to triangulate.
                        GL.glDisable(GL.GL_DEPTH_TEST)
                        GL.glColorMask(
                            GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE
                        )
                        GL.glDepthMask(GL.GL_FALSE)
                        # Enable Stencil, always pass test
                        GL.glEnable(GL.GL_STENCIL_TEST)
                        # always pass stencil test
                        GL.glStencilFunc(GL.GL_ALWAYS, 1, 1)
                        # Toggle parity for every triangle fragment, independent of depth order.
                        GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_INVERT)
                        # Create triangulated stencil:
                        gl_draw_elements(GL.GL_TRIANGLES, triangles)
                        # Reset colour mask and depth settings.
                        GL.glEnable(GL.GL_DEPTH_TEST)
                        GL.glDepthMask(GL.GL_TRUE)
                        GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
                        # Draw only where stencil equals 1 (masked to 1)
                        # GL_INVERT was used, i.e. in case of e.g. 8 bits the value is
                        # either 0 or 0xff, but only the last bit is checked.
                        GL.glStencilFunc(GL.GL_EQUAL, 1, 1)
                        # make stencil read only:
                        GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_KEEP)
                        # Now, write according to stencil
                        gl_draw_elements(GL.GL_TRIANGLES, triangles)
                        # ready, disable stencil
                        GL.glDisable(GL.GL_STENCIL_TEST)

        # Draw selection spheres last so faces cannot hide their selection colour.
        for vertex_index, highlight in self.gl.vertex_highlights.items():
            GL.glColor(
                highlight[0] / 255,
                highlight[1] / 255,
                highlight[2] / 255,
            )
            radius = (
                self.gl.vertex_radius
                if self.gl.vertex_radius > 0
                else self.gl.vertex_display_radius
            )
            if radius not in self.gl.highlight_spheres:
                self.gl.highlight_spheres[radius] = Scenes3D.VSphere(radius=radius)
            self.gl.highlight_spheres[radius].draw(self.vs[vertex_index])

    def to_off(
        self, precision=geomtypes.FLOAT_OUT_PRECISION, info=False, color_floats=False
    ):
        """Return a string representation of the object in the 3D 'OFF' file format.

        precision: the precision that will be used for printing the coordinates of the vertices. It
            is expressed as an integer expressing the amount of digits after the comma that shall be
            used.
        color_floats: whether to export the colours as floating point numbers between 0 and 1. If
            False an integer 0 to 255 is used.
        """

        def w(s1):
            nonlocal s
            return f"{s}{s1}\n"

        s = ""
        s = w("OFF")
        s = w("#")
        s = w(f"# {self.name}")
        s = w("#")
        s = w("# file generated with python script by Marcel Tunnissen")
        if info:
            self.calc_sphere_radii()
            s = w(f"# inscribed sphere(s)    : {self.spheres_radii.inscribed}")
            s = w(f"# mid sphere(s)          : {self.spheres_radii.mid}")
            s = w(f"# circumscribed sphere(s): {self.spheres_radii.circumscribed}")
            dihedral_to_angle = self._get_dihedral_angles()
            for a, es in dihedral_to_angle.items():
                s = w(
                    f"# Dihedral angle: {geomtypes.f2s(a, precision)} rad "
                    f"({geomtypes.f2s(a * RAD2DEG, precision)} degrees) for {len(es)} edges"
                )
                if len(es) > 2:
                    s = w(f"#                 E.g. {es[0]}, {es[1]}, {es[2]} etc")
            len_to_edge = self.create_edge_lengths()
            for norm, es in len_to_edge.items():
                s = w(f"# Length: {geomtypes.f2s(norm, precision)} for {len(es)} edges")
                if len(es) > 2:
                    s = w(f"#         E.g. {es[0]}, {es[1]}, {es[2]}, etc")
        s = w("# Vertices Faces Edges")
        no_of_faces = len(self.fs)
        no_of_edges = len(self.es) // 2
        s = w(f"{len(self.vs)} {no_of_faces} {no_of_edges}")
        s = w("# Vertices")
        for v in self.vs:
            with geomtypes.FloatHandler(precision):
                s = w(
                    f"{geomtypes.RoundedFloat(v[0])} "
                    f"{geomtypes.RoundedFloat(v[1])} "
                    f"{geomtypes.RoundedFloat(v[2])}"
                )
        s = w("# Sides and colours")
        # self._shape_colors[1] = [] : use self._shape_colors[0][0]
        # self._shape_colors[1] = [c0, c1, .. cn] where ci is an index i
        #                     self._shape_colors[0]
        #                     There should be as many colours as faces.
        if len(self._shape_colors[0]) == 1:
            one_col = True
            color = self._shape_colors[0][0]
        else:
            one_col = False
            assert len(self._shape_colors[1]) == len(self.fs)

        def face_str(face):
            """convert face to string in off-format."""
            s = f"{len(face)} "
            for fi in face:
                s += f" {fi}"
            if color_floats:
                s += f"  {color[0] / 255:g} {color[1] / 255:g} {color[2] / 255:g}"
            else:
                s += f"  {color[0]} {color[1]} {color[2]}"
            return s

        if one_col:
            for face in self.fs:
                # the lambda w didn't work: (Ubuntu 9.10, python 2.5.2)
                s += f"{face_str(face)}\n"
        else:
            self.create_face_normals(normalise=True)
            for i in range(no_of_faces):
                face = self.fs[i]
                color = self._shape_colors[0][self._shape_colors[1][i]]
                s = f"{s}{face_str(face)}\n"
                face_normal = self.face_normals[i]
                face_idx_str = f"{face_normal[0]} {face_normal[1]} {face_normal[2]}"
                if info:
                    s = w(f"# face normal: {face_idx_str}")
        if info:
            for i in range(no_of_edges):
                s = w(f"# edge: {self.es[2 * i]} {self.es[2 * i + 1]}")
        s = w("# END")
        return s

    @staticmethod
    def _get_face_plane(vs, face):
        """
        Define a Plane object from a face

        vs: the 3D vertex coordinates
        face: the indices in vs that form the face.
        Returns None if the vertices do not define a plane.
        """
        assert len(face) > 2, "a face should at least be a triangle"
        plane = None
        plane_found = False
        fi_0 = 1
        fi_1 = 2
        while not plane_found:
            try:
                plane = Plane(vs[face[0]], vs[face[fi_0]], vs[face[fi_1]])
                plane_found = True
            except (ValueError, AssertionError):
                fi_1 += 1
                if fi_1 >= len(face):
                    fi_0 += 1
                    fi_1 = fi_0 + 1
                    if fi_1 >= len(face):
                        logging.info("Ignoring degenerate face (line or point?)")
                        break
        return plane

    def _merge_faces_sharing_plane(self, face_indices):
        """Merge face lying in one plane to one compound of faces.

        Faces that don't share a plane will become a compound of one face

        face_indices: a list of face indices, where an index refers to self.fs

        return: a list for face compounds where each elements consists of two elements:
            1. a list of faces (where each face is a list for vertex indices)
            2. the plane (an object of class Plane) the face is lying in.
        """
        result = []

        # Calc all face planes and ignore "fake" faces:
        faces = []
        for i in face_indices:
            face = self.fs[i]
            face_plane = self._get_face_plane(self.vs, face)
            if face_plane is None:
                continue  # not a face
            if face_plane.normal is None:
                continue  # not a face
            faces.append((face, face_plane))

        for face, plane in faces:
            found = False
            logging.debug(
                "checking plane %s for face %s of len %d", plane, face, len(face)
            )
            for existing_face_compound, existing_plane in result:
                if plane == existing_plane:
                    existing_face_compound.append(face)
                    logging.debug("FOUND")
                    found = True
                    break
            if not found:
                logging.debug("Adding new plane")
                result.append(([face], plane))
        return result

    def _rotate_shape_to_hor_plane(self, face_plane):
        """
        Rotate the vertices so that the specified plane is parallel to the XOY plane

        face_plane: an object of class Plane.

        return: a tuple with the updated shape vertices and the same vertices where the z-coordinate
        is removed.
        """
        # Find out how to rotate the shape such that the norm of the base face
        # is parallel to the z-axis to work with a 2D situation:
        # Rotate around the cross product of z-axis and norm
        # with an angle equal to the dot product of the normalised vectors.
        z_axis = vec(0, 0, 1)
        to_2d_angle = geomtypes.RoundedFloat(math.acos(z_axis * face_plane.normal))
        if to_2d_angle in (2 * math.pi, -2 * math.pi, math.pi, -math.pi):
            to_2d_angle = geomtypes.RoundedFloat(0.0)
        if to_2d_angle != 0:
            logging.debug("to_2d_angle: %f", to_2d_angle)
            to_2d_axis = face_plane.normal.cross(z_axis)
            logging.debug("to_2d_axis: %s", to_2d_axis)
            rot_mat = geomtypes.Rot3(angle=to_2d_angle, axis=to_2d_axis)
            vs = [rot_mat * v for v in self.vs]
        else:
            vs = self.vs[:]

        return vs

    # TODO: Instead of face, vs perhaps you should just have a list of vertices for face
    @staticmethod
    def _calc_intersection(intersecting_face, face_plane, hor_plane, z, vs):
        r"""Calculate the intersections for a face with a horizontal plane

        The result will consist of line segments that are part of the face. For a convex face there
        is only one segment, but for a concave there can be more than one.

        Convex case:
                ___________
               /          /
              /__________/
             /     l    / z=0
            /          /
           /__________/

        Where l is the line segment that is returned

        Concave:
             __        ___
            |  \      /   |
            |___\    /____| z=0
            | l1 \  /  l2 |
            |     \/      |
            |_____________|

        Where l1 and l2 are the line segments that are returned in one tuple, see below

        intersecting_face: the face to intersect with the horizontal plane. It is a list of vertex
            indices.
        face_plane: the Plane object in which face is part of.
        hor_plane: the Plane object that defines the horizontal plane to intersect with.
        z: the z-coordinate for the horizontal plane.
        vs: the list of vertex coordinates referred to by the indices in intersecting_face

        return: a tuple with a geom_2d.Line object and a list of line factors that form line
            segments of where the face intersects the horizontal plane. Each segment is represented
            by one pair of factors (2-tuple).
        """
        line_3d = hor_plane.intersect_with_plane(face_plane)
        if line_3d is None:
            logging.debug("No intersection for face")
        else:
            logging.debug(
                "intersecting horizontal plane %s with %s", face_plane, line_3d
            )
            assert geomtypes.RoundedFloat(line_3d.v[2]) == 0, (
                "all intersection lines should be paralell to z = 0, "
                f"but z varies with {line_3d.v[2]} (margin: {geomtypes.FloatHandler.margin})"
            )
            assert geomtypes.RoundedFloat(line_3d.p[2]) == z, (
                f"all intersection lines should ly on z=={z}, "
                f"but z differs {z - line_3d.p[2]} "
                f"(margin: {geomtypes.FloatHandler.margin})"
            )

            # Only use the vertices for this plane for optimisation purpose
            vs = [vs[i] for i in intersecting_face]
            vs_indices = list(range(len(vs)))
            line_2d = geom_2d.Line(line_3d.p[:2], v=line_3d.v[:2])
            # Get the line_2d elements where it intersects the face. One can do this as follows
            #  - translate face plane to XOY (T1)
            #  - translate to rotate around the line (put a point of line in origin) (T2)
            #  - rotate around line so the the plane normal is parallel to the z-axis
            #  - translate the face back within the XoY plane (-T2)
            #  - intersect in 2D
            # However this makes the algorithm very slow. Is is quicker just to project the whole
            # face orthogonally to the XoY plane. The same line factors will be obtained, unless:
            #  - the face normal is orthogonal, or almost for precision reasons, to the XoY plane.
            #  - the face_plane is orthogonal to the horzontal plane. In that case projecting the
            #    vertices to create a polygon to intersect with will all be on one line.
            z_axis = vec(0, 0, 1)
            with geomtypes.FloatHandler(1):
                simplify = face_plane.normal != z_axis and \
                    not geomtypes.FloatHandler.eq(face_plane.normal * z_axis, 0)
            if simplify:
                vs_2d = [geomtypes.Vec(v[:2]) for v in vs]
            else:
                # use the slower method
                # translate with T1 and T2:
                vs = [c - line_3d.p for c in vs]
                # rotate to make plane horizontal and translate back (-T2)
                to_hor_angle = geomtypes.RoundedFloat(
                    math.acos(z_axis * face_plane.normal)
                )
                rot_mat = geomtypes.Rot3(angle=to_hor_angle, axis=line_3d.v)
                t_back = line_3d.p[:]
                vs_2d = [geomtypes.Vec((rot_mat * v)[:2]) + t_back for v in vs]

            polygon_2d = geom_2d.Polygon(vs_2d, vs_indices)
            line_factors = line_2d.intersect_polygon_get_factors(polygon_2d)
            logging.debug("line factors %s", line_factors)
            if line_factors != []:
                return (line_2d, line_factors)
        return ()

    @staticmethod
    def _combine_intersections_to_faces(
        intersection_lines, faces_to_intersect_with, vs
    ):
        """Combine intersection segments with faces to intersect with.

        With the line segments that are valid segments for for the face(s) that are intersecting the
        horizontal plane, check how much of these segments are valid segments in the face(s) we are
        intersecting with, i.e. the face(s) in that horizontal plane. Here valid means what part are
        part of the faces to intersect with, since these segments were created as being part of the
        intersecting faces only.

        So you could have the following situation:
             .---------.
            /  l1       '.  l2
           /  ------   ---+---
          /________________'.

        Where l1 and l2 is defined by one tuple representing one line in intersection lines.

        intersection_lines: an list of tuples consisting of a geom_2d.Line object and a list of line
            factors that are valid factors for the faces that intersect the specified faces
            See _calc_intersection on how these were created.
        faces_to_intersect_with: the faces that are intersected with the intersection_lines.
        vs: the vertex indices as used for the face.

        return: An updated list of tuples consisting of a geom_2d.Line object and a list of line
            factors.
        """
        # for each intersecting set of line segments:
        resulting_intersections = []
        for i, (line_2d, line_factors_0) in enumerate(intersection_lines):
            logging.debug("phase 2: check intersection %d", i)
            # line_2d: the line object representing the line of intersection
            # line_factors_0: the line segment factors valid for the intersecting face
            # line_factors_1: the line segment factors valid for the face to intersect with
            # updated_factors: the valid factors resulting in combining the above.
            #
            #      .---------.                       .---------.
            #     /  l1       '.  l2                /  l1       '. l2
            #    /  ------   ---+---     --->      /  ------   ---+ g1
            #   /  f1   f2  f3   `. f4            /  f1   f2  f3   `.
            #  /___________________'.            /___________________'.
            #
            # For the line L consisting of two segments l1 and l2, represented by the factors
            # (f1, f2) and (f3, f4) the updated factors will be (f1, f2), (f3, g1)

            new_factors = []
            for face_to_intersect_with in faces_to_intersect_with:
                polygon_2d = geom_2d.Polygon(
                    # the face to intersect with is in z=0, so only consider (x, y)
                    [v[:2] for v in vs],
                    face_to_intersect_with,
                )
                line_factors_1 = line_2d.intersect_polygon_get_factors(polygon_2d)
                # So for the case above line_factors_1 consists of (g0, g1):
                #      .---------.
                #     /  l1       '.g1   l2
                # g0 +  ------   ---+---
                #   /  f1   f2  f3   `. f4
                #  /___________________'.
                #
                # Note that even here it holds that there can be more than one segment: i.e. there
                # can be (g0, g1), (g2, g3), etc
                logging.debug("line_factors_1 %s", line_factors_1)
                # Now combine the results of line_factors_0 and line_factors_1:
                # Only keep intersections that fall within 2 segments for
                # both line_factors_0 and line_factors_1.
                i_segment_0 = 0  # segment number in line_factors_0
                i_segment_1 = 0  # segment number in line_factors_1
                # set to True to get the factors for the new segment
                select_segment_0 = True
                select_segment_1 = True
                # initialise f0, f1, g0, g1 to shutdown pylint, note that f0, f1, g0, g1 will always
                # be set, since the variables above are set to True
                f0, f1, g0, g1 = 0, 1, 0, 1

                while i_segment_0 < len(line_factors_0) and i_segment_1 < len(
                    line_factors_1
                ):
                    if select_segment_0:
                        f0 = line_factors_0[i_segment_0][0]
                        f1 = line_factors_0[i_segment_0][1]
                        select_segment_0 = False
                    if select_segment_1:
                        g0 = line_factors_1[i_segment_1][0]
                        g1 = line_factors_1[i_segment_1][1]
                        select_segment_1 = False
                    # Note that always holds f0 < f1 and g0 < g1
                    if f1 <= g0:
                        # f0 - f1  g0 - g1
                        select_segment_0 = True
                    elif g1 <= f0:
                        # g0 - g1  f0 - f1
                        select_segment_1 = True
                    elif f0 <= g0:
                        if f1 <= g1:
                            # f0  g0 - f1  g1
                            new_factors.append((g0, f1))
                            select_segment_0 = True
                        else:
                            # f0  g0 - g1  f1
                            new_factors.append((g0, g1))
                            select_segment_1 = True
                    else:
                        # g0<f0<g1 (and g0<f1)
                        if f1 <= g1:
                            # g0  f0 - f1  g1
                            new_factors.append((f0, f1))
                            select_segment_0 = True
                        else:
                            # g0  f0 - g1  f1
                            new_factors.append((f0, g1))
                            select_segment_1 = True
                    if select_segment_0:
                        i_segment_0 += 1
                    if select_segment_1:
                        i_segment_1 += 1
            resulting_intersections.append((line_2d, new_factors))
        return resulting_intersections

    def _intersect_with_face_in_hor_plane(self, vs, z):
        """
        Intersect all faces with a face in an horizontal plane

        vs: the list of vertices for an shape with an updated orientation so that the face that we
            want to intersect with is in a horizontal plane.
        z: the z-value of the horizontal plane to intersect with. All vertices in the face that we`
            are intersecting with should have a z-coordinate that is, more or less, equal to this
            value.

        return: a tuple of a points list and a polygons list. Each point consists of an X, Y
            coordinate in the plane, while a polygon is a list of indinces in the points list. A
            polygon might also just be an egde.
        """
        hor_plane = PlaneFromNormal(vec(0, 0, 1), vec(0, 0, z))
        logging.debug("hor_plane %s", hor_plane)

        # split faces into
        # 1. faces that ly in the plane: faces_to_intersect_with, i.e. the other faces will be
        #    intersected with these.
        # 2. faces that share line segment(s) with this plane: intersection faces. Only save the
        #    line segments data of these.
        points = [[v[0], v[1]] for v in vs]
        polygons = []
        faces_to_intersect_with = []
        intersection_lines = []
        for f_index, intersecting_face in enumerate(self.fs):
            logging.debug(
                "Intersecting face[%d] = %s with the compound face",
                f_index,
                intersecting_face,
            )
            intersecting_plane = self._get_face_plane(vs, intersecting_face)

            calc_intersection = True
            # check whether the intersection face is in the plane
            if intersecting_plane == hor_plane:
                faces_to_intersect_with.append(intersecting_face)
                polygons.append(intersecting_face)
                logging.debug("Intersecting face shares the plane")
                calc_intersection = False
            else:
                # Skip all faces for which all vertices are on one side of the plane
                # Also remove this case:
                # --.========.-----
                #    \        \
                #     \_______/
                #
                # But not this case:
                #         .
                #        / \
                #---====*---*---------
                #  /         \
                # /___________\
                #
                side = None
                for v_index in intersecting_face:
                    z_value = vs[v_index][2]
                    if side is not None:
                        if (side == -1 and z_value <= z) or (side == 1 and z_value >= z):
                            continue
                        # else vertices are on different sides
                        break
                    # side = None:
                    if z_value < z:
                        side = -1
                    elif z_value > z:
                        side = 1
                else:
                    # it means all vertices are on the same side
                    calc_intersection = False
            if calc_intersection:
                # TODO: I don't like this many parameters:
                intersection_line = self._calc_intersection(
                    intersecting_face, intersecting_plane, hor_plane, z, vs
                )
                if intersection_line:
                    intersection_lines.append(intersection_line)

        intersection_lines = self._combine_intersections_to_faces(
            intersection_lines, faces_to_intersect_with, vs
        )

        last_point = len(points) - 1
        for line_2d, line_factors in intersection_lines:
            for t0, t1 in line_factors:
                points.append(line_2d.get_point(t0))
                points.append(line_2d.get_point(t1))
                last_point += 2
                polygons.append([last_point - 1, last_point])

        return points, polygons

    def to_postscript(
        self,
        face_indices=None,
        scaling=1,
        precision=7,
        page_size=PS.PageSizeA4,
    ):
        """Print in PS For each face where the other faces meet that face.

        Returns a string in PS format that shows the pieces of faces that can
        be used for constructing a physical model of the object.

        The function will for each face check whether it intersects another
        face. By these intersections the face is divided into pieces. All pieces
        are printed, not only the ones that are visible from the outside.

        To get correct results and to prevent asserts it is wise to wrap this method in a
        FloatHandler statement as shown below. It shows an example of using 8 digits when comparing
        floats. Note this is independent of the precision parameter.
            with geomtypes.FloatHandler(precision=8):
                object.to_postscript(..)

        face_indices: an array of faces for which the pieces should be printed. Since many objects
            have symmetry it is not needed to calculate the pieces for each face.
        scaling: All pieces in all faces are scaled by a certain factor in the resulting PS string.
            This factor can be adjusted later in the file itself (after printing the string to a
            file).
        precision: The amount of decimals to use fir floating point numbers in the output string.
        """
        if not face_indices:
            face_indices = list(range(len(self.fs)))
        ps_doc = PS.doc(title=self.name, pageSize=page_size)
        if logging.root.level < logging.DEBUG:
            for i, vertex in enumerate(self.vs):
                logging.debug("V[%d] = %s", i, vertex)

        faces_sharing_planes = self._merge_faces_sharing_plane(face_indices)

        total = len(faces_sharing_planes)
        for i, (faces_sharing_one_plane, face_plane) in enumerate(faces_sharing_planes):
            logging.debug("checking face %d (of %d)", i + 1, total)

            vs = self._rotate_shape_to_hor_plane(face_plane)

            # set z-value for the z-plane, ie plane of intersection
            # TODO: perhaps it is better to take the average of all z coords
            z_base_plane = vs[faces_sharing_one_plane[0][0]][2]
            logging.debug("z_base_face = %s", z_base_plane)

            points_2d, lines_to_draw = self._intersect_with_face_in_hor_plane(
                vs, z_base_plane
            )

            ps_doc.addLineSegments(points_2d, lines_to_draw, scaling, precision)

        return ps_doc.toStr()

    def get_dome(self, level=2):
        """Change the shape towards into a dome shaped model

        This is done by calculating the outer sphere (through the vertices) and projecting parts of
        the shape from the middle onto this sphere.

        level: for level 1 the gravitation centre of each is projected on to the sphere; for level 2
        edge centres are mapped onto the sphere.
        """
        shape = None
        # check if level is in supported domain
        if level < 1 or level > 2:
            return shape
        cols = self.face_props["colors"]
        vs = self.vs[:]
        no_of_vs_org = len(self.vs)
        try:
            self.fs_gravity
        except AttributeError:
            self.calc_fs_gravity()
        outer_radii = self.spheres_radii.circumscribed
        if not isinstance(outer_radii, dict) or not outer_radii:
            self.calc_sphere_radii()
            outer_radii = self.spheres_radii.circumscribed
        if not outer_radii:
            raise ValueError("Dome requires a shape with vertices")
        radius = max(outer_radii)
        fs = []
        col_indices = []

        def add_projected_vs(extra_vs):
            """Add extra vertices to the vertex array."""
            # func global vs, radius
            vs.extend([radius * x.normalize() for x in extra_vs])

        def dome_level_1(f, i):
            # return extra_fs
            # func global no_of_vs_org, cols
            # assumes that the gravity centres will be added to vs in face order
            # independently.
            norm = len(f)
            return [[i + no_of_vs_org, f[j], f[(j + 1) % norm]] for j in range(norm)]

        def dome_level_2(f):
            # f can only be a triangle: no check
            # return (extra_vs, extra_fs) tuple
            # func global: vs
            extra_vs = []
            extra_vs = [(vs[f[i]] + vs[f[(i + 1) % 3]]) / 2 for i in range(3)]
            v_idx_offset = len(vs)
            extra_fs = [
                [v_idx_offset, v_idx_offset + 1, v_idx_offset + 2],
                [f[0], v_idx_offset, v_idx_offset + 2],
                [f[1], v_idx_offset + 1, v_idx_offset],
                [f[2], v_idx_offset + 2, v_idx_offset + 1],
            ]
            return (extra_vs, extra_fs)

        for i, f in enumerate(self.fs):
            if level == 1:
                extra_fs = dome_level_1(f, i)
                # add the gravity centres as assumed by dome_level_1:
                add_projected_vs([self.fs_gravity[i]])
            else:
                norm = len(f)
                if norm == 3:
                    extra_vs, extra_fs = dome_level_2(f)
                    add_projected_vs(extra_vs)
                elif norm > 3:
                    tmp_fs = dome_level_1(f, i)
                    # add the gravity centres as assumed by dome_level_1:
                    add_projected_vs([self.fs_gravity[i]])
                    extra_fs = []
                    for sf in tmp_fs:
                        extra_vs, sx_fs = dome_level_2(sf)
                        add_projected_vs(extra_vs)
                        extra_fs.extend(sx_fs)
            fs.extend(extra_fs)
            col_indices.extend([cols[1][i] for j in range(len(extra_fs))])
        shape = SimpleShape(vs, fs, [], colors=(cols[0], col_indices))
        shape.regen_edges()
        return shape

    def replace_face_by_outline(self, face_index, exp_tol_eq_float=8, flip_normal=False):
        """Replace a face by its outline.

        A self-intersecting face contains holes where it has double coverage when the stencil buffer
        is used. This method will replace a face with the outline, by following the edges in order
        and by just taking right (left) turns at each intersection.

        This will lead to the introduction of extra vertices of which some might already be part of
        the vertex array. I.e. a clean-up might be needed after one or more calls to this method.

        face_index: one face_index in self.fs indicating the face to replace
        exp_tol_eq_float: the tolerance to use when deciding whether 3D coordinates represent the
            same point.
        flip_normal: if set only left turns instead of right turns will be taken
        """
        org_face = self.fs[face_index]
        face = Face([self.vs[org_face[i]] for i in range(len(org_face))])
        if flip_normal:
            face.flip_normal()
        with geomtypes.FloatHandler(exp_tol_eq_float):
            outline = face.outline
            offset = len(self.vs)
            self.vs.extend(outline)
            self.fs[face_index] = [i + offset for i in range(len(outline))]


class CompoundShape(base.Orbitit):
    """
    The class describes a shape that is the result of combining more than one
    SimpleShapes. The resulting shape can be treated as one, e.g. it can be
    exported as one 'OFF' file.
    """

    def __init__(
        self,
        shapes,
        regen_edges=True,
        name="",
    ):
        """
        shapes: a list of SimpleShape objects of which the shape is a compound.
        """
        self._name = name
        self.merge_needed = False
        # This is save so heirs can still use repr_dict from this class
        self.json_class = CompoundShape
        self.set_shapes(shapes)
        self.merged_shape = None
        if regen_edges:
            self.regen_edges()

    def __repr__(self):
        """
        Returns a python string that can be interpreted by Python for the shape
        """
        if len(self._shapes) == 1:
            return repr(self._shapes[0])
        class_name = base.find_module_class_name(self.__class__, __name__)
        s = indent.Str(f"{class_name}(\n")
        s = s.add_incr_line("shapes=[")
        s.incr()
        s = s.glue_line(
            ",\n".join(repr(shape).reindent(s.indent) for shape in self._shapes)
        )
        s = s.add_decr_line("],")
        s = s.add_line(f'name="{self.name}"')
        s = s.add_decr_line(")")
        if __name__ != "__main__":
            s = s.insert(f"{__name__}.")
        return s

    def __iter__(self):
        """Iterate through all shapes."""
        return iter(self._shapes)

    @property
    def name(self):
        """Return the shape name by composing it from the component names."""
        name = self._name
        if not name:
            for shape in self.shapes:
                name += shape.name
        return name

    @name.setter
    def name(self, name: str):
        """Set this shape's name."""
        self._name = name

    @property
    def repr_dict(self):
        """Return a short representation of the object."""
        return {
            "class": base.class_to_json[self.json_class],
            "data": {
                "name": self.name,
                "shapes": [s.repr_dict for s in self.shapes],
            },
        }

    @classmethod
    def from_dict_data(cls, data):
        """Create object from a dictionary created by repr_dict."""
        return cls(
            shapes=[
                base.json_to_class[s["class"]].from_json_dict(s) for s in data["shapes"]
            ],
            name=data["name"],
        )

    def save_file(self, fd):
        """
        Save a shape in a file descriptor

        The caller still need to close the filde descriptor afterwards
        """
        save_file(fd, self)

    def add_shape(self, shape):
        """
        Add shape 'shape' to the current compound.
        """
        shape.gl.force_set_vs = True
        self._shapes.append(shape)
        if len(self._shapes) > 1:
            self._shapes[-1].generate_normals = self._shapes[0].generate_normals
        self.merge_needed = True

    def gl_force_set_vs(self, do):
        """
        Force to set the vertices in OpenGL, independently on the updated vertices flag.

        Normally the vertices in OpenGL are only reprogrammed if the vertices were updated, but
        setting this flag will always reprogram the vertices.
        """
        for shape in self._shapes:
            shape.gl_force_set_vs(do)

    @property
    def shapes(self):
        """Return all shapes of this compound shape"""
        return self._shapes

    def set_shapes(self, shapes):
        """
        Set the shapes all at once.

        Note: you need to make sure yourself to have the generate_normals set
        consistently for all shapes.
        """
        self._shapes = shapes
        self.gl_force_set_vs(True)
        self.merge_needed = True

    def merge_shapes(self):
        """Using the current array of shapes as defined in _shapes,
        initialise this object as a simple Shape.

        The function will create one vs, fs, and es from the current definition
        of _shapes and will initialise this object as a SimpleShape.
        """
        vs = []
        fs = []
        es = []
        ns = []
        col_defs = []
        col_idx = []
        for s in self._shapes:
            vs_offset = len(vs)
            col_offset = len(col_defs)
            s = s.simple_shape
            # Apply shape orientation here, needed, since the can be different
            # for the various shapes
            for v in s.vs:
                vs.append(s.orientation * v)
            for v in s.ns:
                ns.append(s.orientation * v)
            # offset all faces:
            fs.extend([[i + vs_offset for i in f] for f in s.fs])
            es.extend([i + vs_offset for i in s.es])
            col_defs.extend(s.shape_colors[0])
            col_idx.extend([i + col_offset for i in s.shape_colors[1]])
        self.merged_shape = SimpleShape(
            vs=vs, fs=fs, es=es, ns=ns, colors=(col_defs, col_idx), name=self.name
        )
        self.merge_needed = False

    @property
    def simple_shape(self):
        """Return the compound shape as a simple merged and flat shape"""
        if self.merge_needed:
            self.merge_shapes()
        return self.merged_shape

    def clean_shape(self, precision):
        """Return a new shape for which vertices are merged and degenerated faces are deleted.

        The shape will not have any edges.

        precision: number of decimals to consider when deciding whether two floating point numbers
            are equal.
        """
        return self.simple_shape.clean_shape(precision)

    def gl_draw(self):
        """Draws the compound shape as compound shape

        If you want to draw it as one, draw the SimpleShape instead
        """
        for shape in self._shapes:
            shape.gl_draw()

    def regen_edges(self):
        """Regenerate the edges of the shape."""
        for shape in self._shapes:
            shape.regen_edges()
        self.merge_needed = True

    @property
    def vertex_props(self):
        """Return a dictionary of the vertex properties of the compound

        See setter what to expect.
        """
        # Note: cannot use the megedShape, since the vs is not an array of vs
        d = self._shapes[0].vertex_props
        return {
            "vs": self.vs,
            "radius": d["radius"],
            "display_radius": d["display_radius"],
            "color": d["color"],
            "ns": self.ns,
        }

    @vertex_props.setter
    def vertex_props(self, props):
        """Set the vertex properties for a whole compound shape at once

        The properties can be specified as a dictionary with the following keys:
        vs: This is an array of vs. One vs array for each shape element
        ns: This is an array of ns. One ns array for each shape element
        radius: one radius that is valid for all shape elements
        color: one vertex color that is valid for all shape elements

        See the same function in SimpleShape.
        """
        if props:
            if "vs" in props and props["vs"] is not None:
                vs = props["vs"]
            else:
                vs = [None for shape in self._shapes]
            if "ns" in props and props["ns"] is not None:
                ns = props["ns"]
            else:
                ns = [None for shape in self._shapes]
            if "radius" in props:
                radius = props["radius"]
            else:
                radius = None
            if "color" in props:
                color = props["color"]
            else:
                color = None
            if "display_radius" in props:
                display_radius = props["display_radius"]
            else:
                display_radius = None
            assert len(vs) == len(self._shapes)
            assert len(ns) == len(self._shapes)
            for i, shape in enumerate(self._shapes):
                shape.vertex_props = {
                    "vs": vs[i],
                    "ns": ns[i],
                    "radius": radius,
                    "display_radius": display_radius,
                    "color": color,
                }
            self.merge_needed = True

    @property
    def edge_props(self):
        """Return a dictionary of the edge properties of the compound

        See setter what to expect.
        """
        d = self._shapes[0].edge_props
        return {
            "es": self.es,
            "radius": d["radius"],
            "color": d["color"],
            "draw_edges": d["draw_edges"],
        }

    @edge_props.setter
    def edge_props(self, props):
        """Set the edge properties for a whole compound shape at once

        Accepted is a dictionary with the following optional keys:
            es: This is an array of es. One es array for each shape element
            radius: one radius that is valid for all shape elements
            color: a list of colors (see SimpleShape.__init__). This list should contain an element
                for each shape.
            draw_edges: whether to draw the edges at all

        See the same function in SimpleShape.
        """
        if props:
            if "es" in props and props["es"] is not None:
                es = props["es"]
            else:
                es = [None for shape in self._shapes]
            if "radius" in props:
                radius = props["radius"]
            else:
                radius = None
            if "color" in props:
                color = props["color"]
            else:
                color = None
            if "draw_edges" in props:
                draw_edges = props["draw_edges"]
            else:
                draw_edges = None
            for i, shape in enumerate(self._shapes):
                shape.edge_props = {
                    "es": es[i],
                    "radius": radius,
                    "color": color,
                    "draw_edges": draw_edges,
                }
            self.merge_needed = True

    @property
    def face_props(self):
        """Return a dictionary of the face properties of the compound

        See face_props.setter what to expect.
        """
        d = self._shapes[0].face_props
        return {
            "fs": self.fs,
            "colors": self.shape_colors,
            "draw_faces": d["draw_faces"],
        }

    @face_props.setter
    def face_props(self, props):
        """Set the face properties for a whole compound shape at once

        Set to a dictionary with the following keys:
        fs: This is an array of es. One es array for each shape element
        colors: This is an array of colors. One colors set for each shape
                element.
        draw_faces: one draw_faces setting that is valid for all shape elements

        See the same function in SimpleShape.
        """
        if props:
            if "fs" in props and props["fs"] is not None:
                fs = props["fs"]
            else:
                fs = [None for shape in self._shapes]
            if "colors" in props and props["colors"] is not None:
                colors = props["colors"]
            else:
                colors = [None for shape in self._shapes]
            if "draw_faces" in props:
                draw_faces = props["draw_faces"]
            else:
                draw_faces = None
            for i, shape in enumerate(self._shapes):
                shape.face_props = {
                    "fs": fs[i],
                    "colors": colors[i],
                    "draw_faces": draw_faces,
                }
            self.merge_needed = True

    def transform(self, trans):
        """Transform the model using the specified instance of a geomtypes.Trans3 object."""
        for shape in self._shapes:
            shape.transform(trans)
        self.merge_needed = True

    def scale(self, factor):
        """Scale the vertices of the object."""
        for shape in self._shapes:
            shape.scale(factor)
        self.merge_needed = True

    def project_to_sphere(self, radius=1):
        """Project all component vertices onto a sphere, preserving their faces."""
        projected_vertices = [
            _project_vertices_to_sphere(shape.vs, radius) for shape in self._shapes
        ]
        for shape, vertices in zip(self._shapes, projected_vertices):
            shape.vertex_props = {"vs": vertices}
        self.merge_needed = True

    @property
    def dimension(self):
        """The shapes dimension, normally 3."""
        return self._shapes[0].dimension

    @property
    def vs(self):
        """Return an array of shape vertices."""
        return [shape.vs for shape in self._shapes]

    @property
    def ns(self):
        """Return an array of shape (vertex) normals."""
        return [shape.ns for shape in self._shapes]

    @property
    def es(self):
        """Return an array of shape edges."""
        return [shape.es for shape in self._shapes]

    @property
    def fs(self):
        """Return an array of shape faces."""
        return [shape.fs for shape in self._shapes]

    @property
    def shape_colors(self):
        """Get the color settings for all shapes."""
        return [shape.shape_colors for shape in self._shapes]

    @property
    def generate_normals(self):
        """Boolean stating whether vertex normals need to be (re)generated."""
        return self._shapes[0].generate_normals

    def to_off(
        self, precision=geomtypes.FLOAT_OUT_PRECISION, info=False, color_floats=False
    ):
        """Return a representation of the object in the 3D 'OFF' file format.

        See SimpleShape.to_off
        """
        if self.merge_needed:
            self.merge_shapes()
        return self.merged_shape.to_off(precision, info, color_floats)

    def to_postscript(
        self,
        face_indices=None,
        scaling=1,
        precision=7,
        page_size=PS.PageSizeA4,
    ):
        """Print in PS For each face where the other faces meet that face.

        Returns a string in PS format that shows the pieces of faces that can
        be used for constructing a physical model of the object.
        """
        if self.merge_needed:
            self.merge_shapes()
        return self.merged_shape.to_postscript(
            face_indices, scaling, precision, page_size
        )

    def get_dome(self, level=2):
        """Change the shape towards into a dome shaped model

        see SimpleShape.get_dome
        """
        if self.merge_needed:
            self.merge_shapes()
        return self.merged_shape.get_dome(level)

    def get_core(self):
        """Return the convex core of the merged shape."""
        if self.merge_needed:
            self.merge_shapes()
        return self.merged_shape.get_core()


class SymmetricShape(CompoundShape):
    """
    The class describes simple shapes that have a base shape that is reused by
    some transformations. They can be expressed by a subset of all vertices,
    edges and faces. The isometries of the shape are then used to reproduce the
    complete shape.

    Colours can be specified for whole transformations of the base shape.
    """

    def __init__(
        self,
        vs,
        fs,
        es=None,
        ns=None,
        colors=None,
        isometries=None,
        regen_edges=True,
        orientation=None,
        name="SymmetricShape",
    ):
        """
        vs: the vertices in the 3D object: an array of 3 dimension arrays, which
            are the coordinates of the vertices.
        fs: an array of faces. Each face is an array of vertex indices, in the
            order in which the vertices appear in the face.
        es: optional parameter edges. An array of edges. Each edges is 2
            dimensional array that contain the vertex indices of the edge.
        ns: optional array of normals (per vertex) This value might be [] in
            which case the normalised vertices are used. If the value is set it
            is used by gl_draw
        colors: optional array parameter describing the colours. Each element consists of RGB
            channel values (between 0 and 1). There should be an RGB value for each isometry..
        isometries: a list of all isometries that are needed to reproduce all
            parts of the shape can can be transformed from the specified base
            element through an isometry.
        regen_edges: if set to True then the shape will recreate the edges for all faces, i.e. all
            faces will be surrounded by edges. Edges will be filtered so that shared edges between
            faces, i.e. edges that have the same vertex index, only appear once. The creation of
            edges is not optimised and can take a long time.
        orientation: orientation of the base shape. This is an isometry operation.
        name: a string identifier representing the model.
        """
        # this is before creating the base shape, since it check "colors"
        self.base_shape = SimpleShape(
            vs,
            fs,
            es,
            ns=ns,
            colors=([colors[0]], []) if colors else None,
            orientation=orientation,
        )
        self.merged_shape = None
        if regen_edges:
            self.base_shape.regen_edges()
        super().__init__([self.base_shape], name=name)
        # This is save so heirs can still use repr_dict from this class
        self.json_class = SymmetricShape
        self.shape_colors = colors
        self.isometries = isometries if isometries else [E]
        self.order = len(isometries)
        self.needs_apply_isoms = True
        self.show_base_only = False

    def __repr__(self):
        # comment out class name, see comment at __fix_repr__ below:
        # s = indent.Str('%s(\n' % base.find_module_class_name(self.__class__, __name__))
        s = indent.Str("SymmetricShape(\n")
        s = s.add_incr_line("vs=[")
        s.incr()
        try:
            s = s.glue_line(
                ",\n".join(
                    indent.Str(repr(v)).reindent(s.indent) for v in self.base_shape.vs
                )
            )
        except AttributeError:
            logging.error("Are you sure the vertices are all of type geomtypes.Vec3?")
            raise
        s = s.add_decr_line("],")
        s = s.add_line("fs=[")
        s.incr()
        s = s.glue_line(
            ",\n".join(
                indent.Str(repr(f)).reindent(s.indent) for f in self.base_shape.fs
            )
        )
        s = s.add_decr_line("],")
        if self.base_shape.es != []:
            s = s.add_line(f"es={self.base_shape.es},")
        if self.base_shape.ns != []:
            s = s.add_incr_line("ns=[")
            s.incr()
            try:
                s = s.glue_line(
                    ",\n".join(repr(n).reindent(s.indent) for n in self.base_shape.ns)
                )
            except AttributeError:
                logging.error(
                    "Are you sure the normals are all of type geomtypes.Vec3?"
                )
                raise
            s = s.add_decr_line("],")
        s = s.add_line("colors=[")
        s.incr()
        cols = self._shape_colors
        s = s.glue_line(
            ",\n".join(indent.Str(repr(c)).reindent(s.indent) for c in cols)
        )
        s = s.add_decr_line("],")
        if self.isometries is not None:
            s = s.add_line("isometries=[")
            s.incr()
            s = s.glue_line(
                ",\n".join(
                    indent.Str(repr(i)).reindent(s.indent) for i in self.isometries
                )
            )
            s = s.add_decr_line("],")
        s = s.add_line(f"name='{self.name}',")
        s = s.glue_line(
            indent.Str(f"orientation={repr(self.base_shape.orientation)}").reindent(
                s.indent
            )
        )
        s = s.add_decr_line(")")
        if __name__ != "__main__":
            s = s.insert(f"{__name__}.")
        return s

    @property
    def repr_dict(self):
        """Return a short representation of the object."""
        # Note that orientation IS essential here.
        return {
            "class": base.class_to_json[self.json_class],
            "data": {
                "name": self.name,
                "vs": self.base_shape.vs,
                "fs": self.base_shape.fs,
                "cols": self._shape_colors,
                "orientation": self.base_shape.orientation.repr_dict,
                "isometries": [i.repr_dict for i in self.isometries],
            },
        }

    @classmethod
    def from_dict_data(cls, data):
        # older version used a float between 0 and 1
        if isinstance(data["cols"][0], float):
            data["cols"] = [int(chn * 255) for chn in data["cols"]]
        o = data["orientation"]
        return cls(
            data["vs"],
            data["fs"],
            isometries=[
                base.json_to_class[s["class"]].from_json_dict(s)
                for s in data["isometries"]
            ],
            colors=data["cols"],
            orientation=base.json_to_class[o["class"]].from_json_dict(o),
            name=data["name"],
        )

    def merge_shapes(self):
        if self.show_base_only:
            # assuming that the base shape is a simple shape:
            self.merged_shape = self.base_shape
            self.merge_needed = False
        elif self.needs_apply_isoms:
            self.apply_isoms()

        super().merge_shapes()

    @staticmethod
    def _chk_face_colors_par(colors):
        """Check whether the colors parameters is valid.

        If not raise an assert.

        return the default colours (useful if default colors are used)
        """
        if not colors:
            colors = [rgb.gray95[:]]
        else:
            assert len(colors) > 0, "colors should have at least one element"
            col0 = colors[0]
            if isinstance(col0, (float, int)):
                # one colour specified for all
                assert (
                    len(colors) == 3 or len(colors) == 4
                ), f"Expected RGB(A), got {colors}"
                colors = [colors]
            else:
                # several colours specified
                assert isinstance(
                    col0, (list, tuple)
                ), f"expected first colour to be an RGB(A) value, got {col0}"
        return colors

    @property
    def shape_colors(self):
        """Get the color data for this shape (see colors @ __init__)."""
        return self._shape_colors

    @shape_colors.setter
    def shape_colors(self, colors):
        """Check and set the face colours and and save their properties."""
        self._shape_colors = self._chk_face_colors_par(colors)
        self.no_of_cols = len(self._shape_colors)
        self.merge_needed = True
        self.needs_apply_isoms = True

    @property
    def shapes(self):
        """Return all shapes of this compound shape"""
        if self.needs_apply_isoms:
            self.apply_isoms()
        return self._shapes

    def apply_colors(self):
        """
        Divide the shape colors over the isometries and re-assign class field.
        """
        no_of_cols = len(self._shape_colors)
        if no_of_cols != self.order:
            if no_of_cols == 1:
                col_data_per_shape = [self._shape_colors[0] for i in range(self.order)]
            elif no_of_cols < self.order:
                div = self.order // no_of_cols
                mod = self.order % no_of_cols
                col_data_per_shape = []
                for _ in range(div):
                    col_data_per_shape.extend(self._shape_colors)
                col_data_per_shape.extend(self._shape_colors[:mod])
            else:
                col_data_per_shape = (self._shape_colors[: self.order],)
            self._shape_colors = col_data_per_shape
            no_of_cols = len(self._shape_colors)
        # else: nothing to update
        assert no_of_cols == self.order, f"{no_of_cols} != {self.order}"

    def apply_isoms(self):
        """
        Apply the isometry operations for the current properties, like vs and
        colour settings.

        This will create all the individual shapes.
        """
        if len(self._shape_colors) != self.order:
            self.apply_colors()
        shapes = [
            SimpleShape(
                self.base_shape.vs,
                self.base_shape.fs,
                self.base_shape.es,
                ns=self.base_shape.ns,
                colors=([self._shape_colors[i]], []),
                orientation=isom * self.base_shape.orientation,
                name=f"{self.name}_{i}",
            )
            for i, isom in enumerate(self.isometries)
        ]
        self.set_shapes(shapes)
        self.needs_apply_isoms = False

    @property
    def base_vs(self):
        """Get the vertices of the base shape."""
        return self.base_shape.vs

    @base_vs.setter
    def base_vs(self, vs):
        """Set the vertices of the base shape.

        This will make sure that the necessary updates are made when needed.
        """
        assert len(vs) == len(self.base_shape.vs)
        self.base_shape.vertex_props = {"vs": vs}
        self.merge_needed = True
        self.needs_apply_isoms = True

    @property
    def orientation(self):
        """Get the base shape orientation."""
        return self.base_shape.orientation

    @orientation.setter
    def orientation(self, orientation):
        """Set the base shape orientation."""
        self.base_shape.orientation = orientation
        self.needs_apply_isoms = True

    @property
    def base_fs_props(self):
        """Get the face properties for the base_shape."""
        props = self.base_shape.face_props
        return {
            "fs": props["fs"],
            "colors": self._shape_colors[0],
            "draw_faces": self.props["draw_faces"],
        }

    @base_fs_props.setter
    def base_fs_props(self, props):
        """
        Define the properties of the faces for the base element.

        Accepted are the optional (keyword) parameters:
          - fs,
          - colors: see setter of shape_colors
          - colors: one RGB value (tuple / list) or a list of RGB values.
          - draw_faces: boolean stating whether to draw faces (default True)
        Check SimpleShape.face_props for more details.
        """
        if props:
            if "fs" in props and props["fs"] is not None:
                # The base shape must have some colour (which isn't really used
                base_shape_col = ([(241, 241, 241)], ())
                self.base_shape.face_props = {
                    "fs": props["fs"],
                    "colors": base_shape_col,
                }
                self.needs_apply_isoms = True
            if "colors" in props and props["colors"] is not None:
                self.shape_colors = props["colors"]
                self.merge_needed = True
            if "draw_faces" in props and props["draw_faces"] is not None:
                self.base_shape.draw_faces = props["draw_faces"]

    def transform(self, trans):
        """Transform the model using the specified instance of a geomtypes.Trans3 object."""

        def adjust_transform(isom):
            """Adjust the transform to global trans so the same result is obtained"""
            if isom.is_rot():
                return geomtypes.Rot3(angle=isom.angle(), axis=trans * isom.axis())
            if isom.is_rot_inv():
                return geomtypes.RotInv3(angle=isom.angle(), axis=trans * isom.axis())
            # reflection
            return geomtypes.Refl3(normal=trans * isom.plane_normal())

        self.isometries = [adjust_transform(isom) for isom in self.isometries]
        self.orientation = trans * self.orientation
        self.needs_apply_isoms = True

    def scale(self, factor):
        """Scale the vertices of the object."""
        self.base_shape.scale(factor)
        self.needs_apply_isoms = True

    def gl_draw(self):
        if self.show_base_only:
            self.base_shape.gl_draw()
        else:
            if self.needs_apply_isoms:
                self.apply_isoms()
            CompoundShape.gl_draw(self)

    def to_postscript(
        self,
        face_indices=None,
        scaling=1,
        precision=7,
        page_size=PS.PageSizeA4,
    ):
        """Print in PS For each face where the other faces meet that face.

        Returns a string in PS format that shows the pieces of faces that can
        be used for constructing a physical model of the object.
        """
        if self.merge_needed:
            self.merge_shapes()
        if not face_indices:
            # no need to print all faces in orbited, because of symmetry
            face_indices = list(range(len(self.base_shape.fs)))
        return self.simple_shape.to_postscript(
            face_indices, scaling, precision, page_size
        )


class SymmetricShapeSplitCols(SymmetricShape):
    """
    Same as a symmetric shape except that one can define a colour for each individual face.

    For this one shape_colors should be a color argument as in SimpleShape.__init__. which will be
    divided regularly over the symmetries. Optionally send in a list of these, where each element
    should be valid for each symmetry.
    """

    @staticmethod
    def _chk_face_colors_par(colors):
        """Check whether the colors parameters is valid.

        If not raise an assert.
        """
        if not colors:
            colors = [([rgb.gray95[:]], [])]
        assert len(colors) > 0, "colors should have at least one element"
        if isinstance(colors, tuple) or len(colors) == 2:
            colors = [colors]
        for c in colors:
            assert (
                len(c) == 2
            ), f"a colors element should be a 2-tuple (colors, face_i), got {c}"
        return colors

    def apply_isoms(self):
        """
        Apply the isometry operations for the current properties, like vs and
        colour settings.

        This will create all the individual shapes.
        """
        if len(self._shape_colors) != self.order:
            self.apply_colors()
        shapes = [
            SimpleShape(
                self.base_shape.vs,
                self.base_shape.fs,
                self.base_shape.es,
                ns=self.base_shape.ns,
                colors=self._shape_colors[i],
                orientation=isom * self.base_shape.orientation,
                name=f"{self.name}_{i}",
            )
            for i, isom in enumerate(self.isometries)
        ]
        self.set_shapes(shapes)
        self.needs_apply_isoms = False


class OrbitShape(SymmetricShape):
    """
    The class describes simple shapes that are symmetric. They can be expressed
    by a subset of all vertices, edges and faces. The symmetry of the shape is
    then used to reproduce the complete shape. To be able to know how to
    reproduce the shape one needs to know the symmetry of the complete shape and
    one needs to know which symmetry group the of the specified subset is. The
    later is called stabiliser in group algebra.
    From these two one can derive which isometries are needed to reproduce the
    complete shape.
    """

    def __init__(
        self,
        vs,
        fs,
        es=None,
        ns=None,
        final_sym=isometry.E,
        stab_sym=isometry.E,
        colors=None,
        regen_edges=True,
        name="OrbitShape",
        quiet=False,
    ):
        """
        vs: the vertices in the 3D object: an array of 3 dimension arrays, which
            are the coordinates of the vertices.
        fs: an array of faces. Each face is an array of vertex indices, in the
            order in which the vertices appear in the face.
        es: optional parameter edges. An array of edges. Each edges is 2
            dimensional array that contain the vertex indices of the edge.
        ns: optional array of normals (per vertex) This value might be [] in
            which case the normalised vertices are used. If the value is set it
            is used by gl_draw
        final_sym: the resulting symmetry of the shape.
        stab_sym: the symmetry of the stabiliser, which is a subgroup of final_sym
        colors: optional array parameter describing the colours. Each element consists of RGB
            channel values (between 0 and 1). There should be an RGB value for each isometry..
        regen_edges: if set to True then the shape will recreate the edges for all faces, i.e. all
            faces will be surrounded by edges. Edges will be filtered so that shared edges between
            faces, i.e. edges that have the same vertex index, only appear once. The creation of
            edges is not optimised and can take a long time.
        name: a string identifier representing the model.

        As an example: a square is used to define a cube. The square has a D4C4
        symmetry and the cube S4xI. The former is used as stab_sym and the latter
        as final_sym.
        The following parameters can be used:
        with v = lambda x, y, z: geomtypes.Vec3([x, y, z])
        vs = [v(1, 1, 1), v(1, -1, 1), v(1, -1, -1), v(1, 1, -1)] and
        fs = [[0, 1, 2, 3]]
        final_sym = S4xI(setup = {'o4axis0': v(0, 0, 1), 'o4axis1': v(0, 1, 0)})
        stab_sym = D4C4(setup = {'axis_n': v(1, 0, 0), 'normal_r': v(0, 1, 0)})
        colors: the colours per isometry. (use [] for none)
        """
        try:
            fs_quotient_set = final_sym / stab_sym
        except isometry.ImproperSubgroupError:
            logging.error("Stabiliser not a subgroup of final symmetry")
            raise
        len_f = len(final_sym)
        len_s = len(stab_sym)
        assert len_f % len_s == 0, f"Expected divisable group length {len_f} / {len_s}"
        fs_orbit = [coset.get_one() for coset in fs_quotient_set]
        if not quiet:
            logging.info("Applying an orbit of order %d", len(fs_orbit))
        super().__init__(
            vs, fs, es, ns, isometries=fs_orbit, name=name, regen_edges=regen_edges
        )
        # This is save so heirs can still use repr_dict from this class
        self.json_class = OrbitShape
        self.final_sym = final_sym
        self.stab_sym = stab_sym
        if colors != []:
            self.shape_colors = colors

    @property
    def repr_dict(self):
        """Return a short representation of the object."""
        try:
            no_of_cols = self.no_of_cols
        except AttributeError:
            no_of_cols = 1
        return {
            "class": base.class_to_json[self.json_class],
            "data": {
                "name": self.name,
                "vs": self.base_shape.vs,
                "fs": self.base_shape.fs,
                "final_sym": self.final_sym.repr_dict,
                "stab_sym": self.stab_sym.repr_dict,
                "no_of_cols": no_of_cols,
                "cols": self._shape_colors,
            },
        }

    @classmethod
    def from_dict_data(cls, data):
        # older version used a float between 0 and 1
        if isinstance(data["cols"][0][0], float):
            data["cols"] = [[int(chn * 255) for chn in d] for d in data["cols"]]
        result = cls(
            data["vs"],
            data["fs"],
            final_sym=isometry.Set.from_json_dict(data["final_sym"]),
            stab_sym=isometry.Set.from_json_dict(data["stab_sym"]),
            colors=data["cols"],
            name=data["name"],
        )
        return result

    def __repr__(self):
        # This repr should be fixed, since you cannot be sure in which order the
        # isometry operation will be printed (there is no ordering in a Set.
        # This requires a more user friendly class interface for the user:
        # provide an array of colours and a symmetry (and index) on which the
        # colouring is based. For now fall back on the parental repr.
        s = indent.Str(f"{base.find_module_class_name(self.__class__, __name__)}(\n")
        s = s.add_incr_line("vs=[")
        s.incr()
        try:
            s = s.glue_line(
                ",\n".join(
                    indent.Str(repr(v)).reindent(s.indent) for v in self.base_shape.vs
                )
            )
        except AttributeError:
            logging.error("Are you sure the vertices are all of type geomtypes.Vec3?")
            raise
        s = s.add_decr_line("],")
        s = s.add_line("fs=[")
        s.incr()
        s = s.glue_line(
            ",\n".join(
                indent.Str(repr(f)).reindent(s.indent) for f in self.base_shape.fs
            )
        )
        s = s.add_decr_line("],")
        if self.base_shape.es != []:
            s = s.add_line(f"es={self.base_shape.es},")
        if self.base_shape.ns != []:
            s = s.add_incr_line("ns=[")
            s.incr()
            try:
                s = s.glue_line(
                    ",\n".join(repr(n).reindent(s.indent) for n in self.base_shape.ns)
                )
            except AttributeError:
                logging.error(
                    "Are you sure the normals are all of type geomtypes.Vec3?"
                )
                raise
            s = s.add_decr_line("],")
        s = s.add_line("colors=[")
        s.incr()
        cols = self._shape_colors
        s = s.glue_line(
            ",\n".join(indent.Str(repr(c)).reindent(s.indent) for c in cols)
        )
        s = s.add_decr_line("],")
        s = s.add_line("final_sym=")
        s.incr()
        s = s.glue_line((repr(self.final_sym) + ",").reindent(s.indent))
        s.decr()
        s = s.add_line("stab_sym=")
        s.incr()
        s = s.glue_line((repr(self.stab_sym) + ",").reindent(s.indent))
        s.decr()
        s = s.add_line(f"name='{self.name}',")
        s = s.add_decr_line(")")
        if __name__ != "__main__":
            s = s.insert(f"{__name__}.")
        return s

    def set_cols(self, colours, stab_sym):
        """
        Use the colours as specied and divide them according stab_sym

        colours: an array with rgb colour defs.
        stab_sym: the colours will be divided in a symmetric way, ie. in such a way that the base
            parts with the same colour have the symmetry stab_sym. For this to happen:
                1. the following is required:
                   - stab_sym is a subgroup of final_sym at object creation.
                2. the following is usually the case:

            An example of the usual case. A square is used to define a cube as explained in
            __init__. former is used as stab_sym at object creation and the latter as final_sym.
            CONTINUE here: testing cube example.., really need to read a Scene...
        """


class Scene(ABC):
    """
    Used for creating scenes in the PolyhedraBrowser.

    To implement a scene one typically needs to do the following:
    1. implement a class derived from geom_3d.SimpleShape
    2. implement a class derived from a wx.Frame window that controls the layout
       of a shape object from step 1.
    3. implement a scene class derived from this class as follows:
       class MyScene(geom_3d.Scene):
           def __init__(self, parent, canvas):
               geom_3d.Scene.__init__(self, MyShape, MyCtrlWin, parent, canvas)
       where MyShape is the class from step 1 and MyCtrlWin is the class from
       step 2.
    """

    def __init__(self, shape_class, ctrl_win_class, parent, canvas):
        """Create an object of the Scene class

        shape_class: a class derived from geom_3d.SimpleShape
        ctrl_win_class: a class derived from wx.Frame implementing controls to change the properties
            of the shape dynamically.
        parent: the main window of the application.
        canvas: the canvas on which the shape is supposed to be drawn with
                OpenGL.
        """
        self.shape = shape_class()
        self.ctrl_win = ctrl_win_class(self.shape, canvas, parent, wx.ID_ANY)

    def close(self):
        """Close the current scene and destroy all its widgets"""
        try:
            self.ctrl_win.Close(True)
        except RuntimeError:
            # The user probably closed the window already
            pass


# Classes that support conversion from and to JSON:
base.class_to_json[SimpleShape] = "shape"
base.class_to_json[CompoundShape] = "compound_shape"
base.class_to_json[SymmetricShape] = "symmetric_shape"
base.class_to_json[OrbitShape] = "orbit_shape"
base.json_to_class["shape"] = SimpleShape
base.json_to_class["compound_shape"] = CompoundShape
base.json_to_class["symmetric_shape"] = SymmetricShape
base.json_to_class["orbit_shape"] = OrbitShape
