#!/usr/bin/env python3
"""Keep plots of land as exact shapes and combine them (commands on stdin).

A shape is held as its rings in the printed form; all set operations work on
the directed boundary edges, which have the shape on their left.
"""

import re
import sys
from fractions import Fraction
from functools import cached_property

LIMIT = 10000
MAX_CORNERS = 100

if hasattr(sys, "set_int_max_str_digits"):
    sys.set_int_max_str_digits(0)


class CommandError(Exception):
    """A command that cannot be carried out; the message is what gets printed."""


# --------------------------------------------------------------------------
# Elementary geometry on points (x, y).


def cross(o, a, b):
    """Positive if b lies to the left of the line from o to a."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def on_segment(p, a, b):
    return (cross(a, b, p) == 0
            and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def boxes_apart(a, b, c, d):
    return any(max(a[i], b[i]) < min(c[i], d[i])
               or max(c[i], d[i]) < min(a[i], b[i]) for i in (0, 1))


def meeting_points(a, b, c, d):
    """Points that describe where the segments ab and cd meet.

    For a single common point that point; for a common stretch its two ends.
    """
    if boxes_apart(a, b, c, d):
        return []
    d1, d2 = cross(c, d, a), cross(c, d, b)
    d3, d4 = cross(a, b, c), cross(a, b, d)
    if d1 == 0 and d2 == 0:
        ends = {p for p, s, t in ((a, c, d), (b, c, d), (c, a, b), (d, a, b))
                if on_segment(p, s, t)}
        return list(ends)
    if d1 * d2 > 0 or d3 * d4 > 0:
        return []
    t = d1 / (d1 - d2)
    return [(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))]


def split_edges(edges):
    """Cut all edges wherever they meet; returns one list of pieces per edge."""
    cuts = [{a, b} for a, b in edges]
    for i, (a, b) in enumerate(edges):
        for j in range(i + 1, len(edges)):
            for point in meeting_points(a, b, *edges[j]):
                cuts[i].add(point)
                cuts[j].add(point)
    result = []
    for (a, b), points in zip(edges, cuts):
        # Points of one segment are ordered along it by their coordinates.
        ordered = sorted(points, reverse=b < a)
        result.append(list(zip(ordered, ordered[1:])))
    return result


def doubled_area(ring):
    return sum(a[0] * b[1] - a[1] * b[0]
               for a, b in zip(ring, ring[1:] + ring[:1]))


def contains_inside(edges, p):
    """Ray casting; p must not lie on the boundary."""
    x, y = p
    inside = False
    for a, b in edges:
        if (a[1] > y) != (b[1] > y):
            if a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]) > x:
                inside = not inside
    return inside


# --------------------------------------------------------------------------
# From boundary edges to rings.


def turn_angle(direction, other):
    """Grows with the angle from `direction` to `other`, leftwards positive."""
    c = direction[0] * other[1] - direction[1] * other[0]
    d = direction[0] * other[0] + direction[1] * other[1]
    value = 1 - d / (abs(d) + abs(c))
    return value if c >= 0 else -value


def vector(a, b):
    return (b[0] - a[0], b[1] - a[1])


def trace_rings(edges):
    """Canonical rings of the boundary given by elementary directed edges."""
    leaving = {}
    for a, b in edges:
        leaving.setdefault(a, []).append(b)
    unused = set(edges)
    rings = []
    while unused:
        start = edge = unused.pop()
        walk = []
        while True:
            a, b = edge
            walk.append(a)
            unused.discard(edge)
            incoming = vector(a, b)
            edge = (b, max(leaving[b],
                           key=lambda c: turn_angle(incoming, vector(b, c))))
            if edge == start:
                break
        rings.append(canonical_ring(walk))
    return sorted(rings)


def canonical_ring(walk):
    corners = [p for i, p in enumerate(walk)
               if cross(walk[i - 1], p, walk[(i + 1) % len(walk)]) != 0]
    lowest = min(corners)
    return min(corners[i:] + corners[:i]
               for i, p in enumerate(corners) if p == lowest)


# --------------------------------------------------------------------------
# Shapes.


class Shape:
    def __init__(self, rings=()):
        self.rings = list(rings)

    @classmethod
    def from_edges(cls, edges):
        return cls(trace_rings(edges))

    @classmethod
    def polygon(cls, corners):
        """A simple polygon given in either direction."""
        if doubled_area(corners) < 0:
            corners = corners[::-1]
        return cls.from_edges(list(zip(corners, corners[1:] + corners[:1])))

    @cached_property
    def edges(self):
        return [edge for ring in self.rings
                for edge in zip(ring, ring[1:] + ring[:1])]

    @property
    def points(self):
        return [p for ring in self.rings for p in ring]

    @property
    def empty(self):
        return not self.rings

    def area(self):
        return Fraction(sum(doubled_area(ring) for ring in self.rings), 2)

    def box(self):
        xs, ys = zip(*self.points)
        return (min(xs), min(ys)), (max(xs), max(ys))

    def on_border(self, p):
        return any(on_segment(p, a, b) for a, b in self.edges)

    def inside(self, p):
        return not self.on_border(p) and contains_inside(self.edges, p)

    def combine(self, other, keep):
        """The set of points for which keep(in self, in other) holds."""
        pieces = split_edges(self.edges + other.edges)
        count = len(self.edges)
        own = {e for group in pieces[:count] for e in group}
        theirs = {e for group in pieces[count:] for e in group}
        result = []
        seen = set()
        for a, b in own | theirs:
            if (b, a) in seen:
                continue
            seen.add((a, b))
            middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            sides = []  # (inside on the left of ab, inside on the right)
            for shape, border in ((self, own), (other, theirs)):
                if (a, b) in border:
                    sides.append((True, False))
                elif (b, a) in border:
                    sides.append((False, True))
                else:
                    inside = contains_inside(shape.edges, middle)
                    sides.append((inside, inside))
            left = keep(sides[0][0], sides[1][0])
            right = keep(sides[0][1], sides[1][1])
            if left != right:
                result.append((a, b) if left else (b, a))
        return Shape.from_edges(result)

    def union(self, other):
        return self.combine(other, lambda a, b: a or b)

    def intersection(self, other):
        return self.combine(other, lambda a, b: a and b)

    def difference(self, other):
        return self.combine(other, lambda a, b: a and not b)

    def split_by_line(self, p, q):
        """The parts left and right of the line from p to q."""
        if self.empty:
            return Shape(), Shape()
        (x0, y0), (x1, y1) = self.box()
        box = [(x0 - 1, y0 - 1), (x1 + 1, y0 - 1),
               (x1 + 1, y1 + 1), (x0 - 1, y1 + 1)]
        half = []
        for a, b in zip(box, box[1:] + box[:1]):
            side_a, side_b = cross(p, q, a), cross(p, q, b)
            if side_a >= 0:
                half.append(a)
            if side_a * side_b < 0:
                t = side_a / (side_a - side_b)
                half.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        if len(half) < 3 or doubled_area(half) == 0:
            return Shape(), self
        left = Shape.polygon(half)
        return self.intersection(left), self.difference(left)

    def hull(self):
        points = sorted(set(self.points))
        if not points:
            return Shape()

        def chain(sequence):
            result = []
            for p in sequence:
                while len(result) > 1 and cross(result[-2], result[-1], p) <= 0:
                    result.pop()
                result.append(p)
            return result[:-1]

        return Shape.polygon(chain(points) + chain(points[::-1]))

    def transform(self, function, mirrored=False):
        edges = [(function(a), function(b)) for a, b in self.edges]
        if mirrored:
            edges = [(b, a) for a, b in edges]
        # Rings may touch in the middle of a side, so cut there again.
        return Shape.from_edges([e for group in split_edges(edges) for e in group])


def border_meets_itself(corners):
    n = len(corners)
    sides = [(corners[i], corners[(i + 1) % n]) for i in range(n)]
    if any(a == b for a, b in sides):
        return True
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                first, second = (i, j) if j == i + 1 else (j, i)
                a, b = sides[first]
                c = sides[second][1]
                back = (a[0] - b[0]) * (c[0] - b[0]) + (a[1] - b[1]) * (c[1] - b[1])
                if cross(a, b, c) == 0 and back > 0:
                    return True
            elif meeting_points(*sides[i], *sides[j]):
                return True
    return False


def compare(name_a, a, name_b, b):
    if a.rings == b.rings:
        return "equal"
    if a.difference(b).empty:
        return f"{name_a} inside {name_b}"
    if b.difference(a).empty:
        return f"{name_b} inside {name_a}"
    common = a.intersection(b)
    if not common.empty:
        return f"overlap, area {common.area()}"
    touching = False
    for p, q in a.edges:
        for r, s in b.edges:
            points = meeting_points(p, q, r, s)
            if len(points) > 1:
                return "share a border"
            touching = touching or bool(points)
    return "touch" if touching else "apart"


# --------------------------------------------------------------------------
# Commands.

NAME = re.compile(r"[a-z][a-z0-9]*")
COORDINATE = re.compile(r"-?[0-9]+(/[0-9]+)?")

# Kinds of fields: "n" a name, "o" the name of an existing plot, "c" a coordinate.
SIGNATURES = {
    "join": "noo", "common": "noo", "minus": "noo",
    "cut": "nnocccc", "hull": "no", "move": "nocc", "turn": "nocc",
    "flip": "noc", "drop": "o", "show": "o", "area": "o",
    "compare": "oo", "at": "cc", "list": "",
}


def parse_coordinate(field):
    if not COORDINATE.fullmatch(field):
        return None
    try:
        value = Fraction(field)
    except ZeroDivisionError:
        return None
    return value if -LIMIT <= value <= LIMIT else None


def point_text(p):
    return f"{p[0]},{p[1]}"


class Land:
    def __init__(self):
        self.plots = {}  # name -> Shape, in the order the names came up

    def execute(self, line):
        word, *fields = line.split()
        if word == "plot":
            corners = (len(fields) - 1) // 2
            if len(fields) % 2 == 0 or not 3 <= corners <= MAX_CORNERS:
                raise CommandError("wrong number of fields")
            signature = "n" + "c" * (2 * corners)
        elif word in SIGNATURES:
            signature = SIGNATURES[word]
            if len(fields) != len(signature):
                raise CommandError("wrong number of fields")
        else:
            raise CommandError(f"unknown command {word}")
        return getattr(self, "do_" + word)(*self.read_fields(signature, fields))

    def read_fields(self, signature, fields):
        values = []
        for kind, field in zip(signature, fields):
            if kind == "c":
                value = parse_coordinate(field)
            else:
                value = field if NAME.fullmatch(field) else None
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        for kind, value in zip(signature, values):
            if kind == "o" and value not in self.plots:
                raise CommandError(f"unknown plot {value}")
        return values

    def do_plot(self, name, *numbers):
        corners = list(zip(numbers[::2], numbers[1::2]))
        if border_meets_itself(corners):
            raise CommandError("border meets itself")
        self.plots[name] = Shape.polygon(corners)
        return []

    def do_join(self, new, a, b):
        self.plots[new] = self.plots[a].union(self.plots[b])
        return []

    def do_common(self, new, a, b):
        self.plots[new] = self.plots[a].intersection(self.plots[b])
        return []

    def do_minus(self, new, a, b):
        self.plots[new] = self.plots[a].difference(self.plots[b])
        return []

    def do_cut(self, left, right, a, x1, y1, x2, y2):
        if left == right:
            raise CommandError("names must differ")
        if (x1, y1) == (x2, y2):
            raise CommandError("points must differ")
        parts = self.plots[a].split_by_line((x1, y1), (x2, y2))
        self.plots[left], self.plots[right] = parts
        return []

    def do_hull(self, new, a):
        self.plots[new] = self.plots[a].hull()
        return []

    def do_move(self, new, a, dx, dy):
        self.plots[new] = self.plots[a].transform(
            lambda p: (p[0] + dx, p[1] + dy))
        return []

    def do_turn(self, new, a, x, y):
        self.plots[new] = self.plots[a].transform(
            lambda p: (x - (p[1] - y), y + (p[0] - x)))
        return []

    def do_flip(self, new, a, x):
        self.plots[new] = self.plots[a].transform(
            lambda p: (2 * x - p[0], p[1]), mirrored=True)
        return []

    def do_drop(self, name):
        del self.plots[name]
        return []

    def do_show(self, name):
        rings = self.plots[name].rings
        if not rings:
            return [f"{name}: empty"]
        kinds = ["piece" if doubled_area(ring) > 0 else "hole" for ring in rings]
        lines = [f"{name}: {kinds.count('piece')} pieces, "
                 f"{kinds.count('hole')} holes"]
        lines += [f"  {kind} " + " ".join(map(point_text, ring))
                  for kind, ring in zip(kinds, rings)]
        return lines

    def do_area(self, name):
        shape = self.plots[name]
        if shape.empty:
            return [f"{name}: area 0"]
        low, high = shape.box()
        return [f"{name}: area {shape.area()}, "
                f"box {point_text(low)} to {point_text(high)}"]

    def do_compare(self, a, b):
        for name in (a, b):
            if self.plots[name].empty:
                raise CommandError(f"plot {name} is empty")
        return [compare(a, self.plots[a], b, self.plots[b])]

    def do_at(self, x, y):
        point = (x, y)
        lines = []
        for label, test in (("inside", Shape.inside), ("border", Shape.on_border)):
            names = [n for n, shape in self.plots.items() if test(shape, point)]
            if names:
                lines.append(f"{label}: " + ", ".join(names))
        return lines or ["nothing here"]

    def do_list(self):
        return [f"{name}: area {shape.area()}"
                for name, shape in self.plots.items()] or ["no plots"]


def main():
    land = Land()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            for output in land.execute(line):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
