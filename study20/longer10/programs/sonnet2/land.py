#!/usr/bin/env python3
"""Keep plots of land as exact polygonal regions and combine them.

A region is stored in canonical form as its border rings, each a tuple of
corners walked with the region on the left.  All arithmetic uses fractions.
"""

import functools
import re
import sys
from fractions import Fraction

COORDINATE_LIMIT = 10000


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""


# --- basic geometry ----------------------------------------------------------

def sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def cross(u, v):
    return u[0] * v[1] - u[1] * v[0]


def dot(u, v):
    return u[0] * v[0] + u[1] * v[1]


def on_segment(p, a, b):
    """Whether p lies on the closed segment from a to b."""
    return (cross(sub(b, a), sub(p, a)) == 0
            and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def boxes_meet(s, t):
    return all(min(s[0][i], s[1][i]) <= max(t[0][i], t[1][i])
               and min(t[0][i], t[1][i]) <= max(s[0][i], s[1][i])
               for i in (0, 1))


def meeting_points(s, t):
    """Points that delimit the common part of two segments (maybe none)."""
    if not boxes_meet(s, t):
        return []
    a, b = s
    c, d = t
    r, q = sub(b, a), sub(d, c)
    denominator = cross(r, q)
    if denominator:
        u = cross(sub(c, a), q) / denominator
        v = cross(sub(c, a), r) / denominator
        if 0 <= u <= 1 and 0 <= v <= 1:
            return [(a[0] + u * r[0], a[1] + u * r[1])]
        return []
    ends = [p for p in (a, b) if on_segment(p, c, d)]
    ends += [p for p in (c, d) if on_segment(p, a, b)]
    return list(set(ends))


def signed_area(ring):
    return sum(cross(a, b) for a, b in ring_edges(ring)) / 2


def ring_edges(ring):
    return [(ring[i - 1], ring[i]) for i in range(len(ring))]


def parity_inside(point, edges):
    """Whether a point that is on no edge is enclosed by the edges."""
    x, y = point
    inside = False
    for (ax, ay), (bx, by) in edges:
        if (ay > y) != (by > y):
            if ax + (y - ay) * (bx - ax) / (by - ay) > x:
                inside = not inside
    return inside


# --- rings -------------------------------------------------------------------

def _leftmost_first(incoming):
    """Sort key that puts the direction turning most to the left first."""
    def side(direction):
        turn = cross(incoming, direction)
        return (turn > 0) - (turn < 0)

    def compare(a, b):
        if side(a[1]) != side(b[1]):
            return side(b[1]) - side(a[1])
        turn = cross(a[1], b[1])
        return (turn > 0) - (turn < 0)

    return functools.cmp_to_key(compare)


def trace_rings(edges):
    """Join directed border edges, which meet only at their ends, to rings."""
    outgoing = {}
    for a, b in edges:
        outgoing.setdefault(a, []).append(b)

    def successor(a, b):
        choices = [(c, sub(c, b)) for c in outgoing[b]]
        if len(choices) == 1:
            return b, choices[0][0]
        return b, min(choices, key=_leftmost_first(sub(b, a)))[0]

    unused = set(edges)
    rings = []
    while unused:
        edge = unused.pop()
        walk = [edge[0]]
        following = successor(*edge)
        while following != edge:
            unused.remove(following)
            walk.append(following[0])
            following = successor(*following)
        rings.append(canonical_ring(walk))
    return sorted(rings)


def canonical_ring(walk):
    """Keep the corners only and start where the list is smallest."""
    corners = [
        p for i, p in enumerate(walk)
        if cross(sub(p, walk[i - 1]), sub(walk[(i + 1) % len(walk)], p)) != 0
    ]
    smallest = min(corners)
    return min(tuple(corners[i:] + corners[:i])
               for i, p in enumerate(corners) if p == smallest)


# --- regions -----------------------------------------------------------------

class Region:
    """An immutable area of the plane, given by its canonical rings."""

    def __init__(self, rings=()):
        self.rings = tuple(sorted(rings))

    def edges(self):
        return [edge for ring in self.rings for edge in ring_edges(ring)]

    def vertices(self):
        return [p for ring in self.rings for p in ring]

    def is_empty(self):
        return not self.rings

    def area(self):
        return sum((signed_area(ring) for ring in self.rings), Fraction(0))

    def box(self):
        xs, ys = zip(*self.vertices())
        return (min(xs), min(ys)), (max(xs), max(ys))

    def on_border(self, point):
        return any(on_segment(point, a, b) for a, b in self.edges())

    def contains_inside(self, point):
        return not self.on_border(point) and parity_inside(point, self.edges())

    def transformed(self, function, mirrored=False):
        """Apply a rigid motion; a mirroring one reverses every walk."""
        rings = []
        for ring in self.rings:
            walk = [function(p) for p in ring]
            if mirrored:
                walk.reverse()
            rings.append(canonical_ring(walk))
        return Region(rings)


def split_edges(edges):
    """Cut all segments wherever another one meets them."""
    cuts = [{a, b} for a, b in edges]
    for i, first in enumerate(edges):
        for j in range(i + 1, len(edges)):
            for point in meeting_points(first, edges[j]):
                cuts[i].add(point)
                cuts[j].add(point)
    pieces = []
    for (a, b), points in zip(edges, cuts):
        direction = sub(b, a)
        ordered = sorted(points, key=lambda p: dot(sub(p, a), direction))
        pieces.extend(zip(ordered, ordered[1:]))
    return pieces


def combine(first, second, keep):
    """Boolean operation; keep(in_first, in_second) selects the result."""
    first_edges, second_edges = first.edges(), second.edges()
    pieces = split_edges(first_edges + second_edges)
    directed = [_directed_pieces(pieces, edges)
                for edges in (first_edges, second_edges)]

    border = []
    seen = set()
    for a, b in pieces:
        if (a, b) in seen or (b, a) in seen:
            continue
        seen.add((a, b))
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        sides = []  # (left is inside, right is inside) for both operands
        for own, region_edges in zip(directed, (first_edges, second_edges)):
            if (a, b) in own:
                sides.append((True, False))
            elif (b, a) in own:
                sides.append((False, True))
            else:
                inside = parity_inside(middle, region_edges)
                sides.append((inside, inside))
        left = keep(sides[0][0], sides[1][0])
        right = keep(sides[0][1], sides[1][1])
        if left != right:
            border.append((a, b) if left else (b, a))
    return Region(trace_rings(border))


def _directed_pieces(pieces, edges):
    """The pieces that run along one of the edges, in the same direction."""
    return {
        (a, b) for a, b in pieces
        if any(on_segment(a, c, d) and on_segment(b, c, d)
               and dot(sub(b, a), sub(d, c)) > 0 for c, d in edges)
    }


def union(a, b):
    return combine(a, b, lambda x, y: x or y)


def intersection(a, b):
    return combine(a, b, lambda x, y: x and y)


def difference(a, b):
    return combine(a, b, lambda x, y: x and not y)


def polygon(corners):
    """A region from a simple polygon given either way round."""
    ring = list(corners)
    if signed_area(ring) < 0:
        ring.reverse()
    return Region([canonical_ring(ring)])


def is_simple(corners):
    """Whether the closed border through the corners never meets itself."""
    sides = ring_edges(corners)
    count = len(sides)
    if any(a == b for a, b in sides):
        return False
    for i in range(count):
        for j in range(i + 1, count):
            points = meeting_points(sides[i], sides[j])
            if j == i + 1:
                allowed = [sides[i][1]]
            elif i == 0 and j == count - 1:
                allowed = [sides[i][0]]
            else:
                allowed = []
            if points and points != allowed:
                return False
    return True


def left_half_plane(region, start, end):
    """A polygon that covers the part of the region left of the line."""
    (low_x, low_y), (high_x, high_y) = region.box()
    box = [(low_x - 1, low_y - 1), (high_x + 1, low_y - 1),
           (high_x + 1, high_y + 1), (low_x - 1, high_y + 1)]
    direction = sub(end, start)
    clipped = []
    for a, b in ring_edges(box):
        side_a = cross(direction, sub(a, start))
        side_b = cross(direction, sub(b, start))
        if side_a * side_b < 0:
            t = side_a / (side_a - side_b)
            clipped.append((a[0] + t * (b[0] - a[0]),
                            a[1] + t * (b[1] - a[1])))
        if side_b >= 0:
            clipped.append(b)
    if len(clipped) < 3 or signed_area(clipped) == 0:
        return Region()
    return polygon(clipped)


def convex_hull(points):
    points = sorted(set(points))

    def chain(sequence):
        result = []
        for p in sequence:
            while (len(result) > 1
                   and cross(sub(result[-1], result[-2]),
                             sub(p, result[-2])) <= 0):
                result.pop()
            result.append(p)
        return result[:-1]

    return polygon(chain(points) + chain(reversed(points)))


def relation(a, b, name_a, name_b):
    """How two plots that are not empty lie to each other."""
    if a.rings == b.rings:
        return "equal"
    if difference(a, b).is_empty():
        return f"{name_a} inside {name_b}"
    if difference(b, a).is_empty():
        return f"{name_b} inside {name_a}"
    common = intersection(a, b)
    if not common.is_empty():
        return f"overlap, area {common.area()}"
    touching = False
    for s in a.edges():
        for t in b.edges():
            points = meeting_points(s, t)
            if len(points) > 1:
                return "share a border"
            touching = touching or bool(points)
    return "touch" if touching else "apart"


# --- commands ----------------------------------------------------------------

NAME = re.compile("[a-z][a-z0-9]*")
COORDINATE = re.compile("-?[0-9]+(/[0-9]+)?")


def parse_name(field):
    if not NAME.fullmatch(field):
        raise CommandError(f"bad field {field}")
    return field


def parse_coordinate(field):
    if COORDINATE.fullmatch(field):
        try:
            value = Fraction(field)
        except ZeroDivisionError:
            pass
        else:
            if abs(value) <= COORDINATE_LIMIT:
                return value
    raise CommandError(f"bad field {field}")


def format_point(point):
    return f"{point[0]},{point[1]}"


class Land:
    # Field kinds of each command: n = a name, c = a coordinate.
    SIGNATURES = {
        "join": "nnn", "common": "nnn", "minus": "nnn", "cut": "nnncccc",
        "hull": "nn", "move": "nncc", "turn": "nncc", "flip": "nnc",
        "drop": "n", "show": "n", "area": "n", "compare": "nn", "at": "cc",
        "list": "",
    }
    # Positions of the fields that name plots which have to exist.
    SOURCES = {
        "join": (1, 2), "common": (1, 2), "minus": (1, 2), "cut": (2,),
        "hull": (1,), "move": (1,), "turn": (1,), "flip": (1,),
        "drop": (0,), "show": (0,), "area": (0,), "compare": (0, 1),
    }

    def __init__(self):
        self.plots = {}  # insertion order is the order of the plots

    def execute(self, words):
        command, fields = words[0], words[1:]
        if command == "plot":
            signature = self._plot_signature(fields)
        elif command in self.SIGNATURES:
            signature = self.SIGNATURES[command]
        else:
            raise CommandError(f"unknown command {command}")
        if signature is None or len(fields) != len(signature):
            raise CommandError("wrong number of fields")
        values = [parse_name(f) if kind == "n" else parse_coordinate(f)
                  for f, kind in zip(fields, signature)]
        for position in self.SOURCES.get(command, ()):
            if values[position] not in self.plots:
                raise CommandError(f"unknown plot {values[position]}")
        return getattr(self, "_do_" + command)(*values) or []

    @staticmethod
    def _plot_signature(fields):
        corners, rest = divmod(len(fields) - 1, 2)
        if rest or not 3 <= corners <= 100:
            return None
        return "n" + "cc" * corners

    def _do_plot(self, name, *coordinates):
        corners = list(zip(coordinates[::2], coordinates[1::2]))
        if not is_simple(corners):
            raise CommandError("border meets itself")
        self.plots[name] = polygon(corners)

    def _do_join(self, new, a, b):
        self.plots[new] = union(self.plots[a], self.plots[b])

    def _do_common(self, new, a, b):
        self.plots[new] = intersection(self.plots[a], self.plots[b])

    def _do_minus(self, new, a, b):
        self.plots[new] = difference(self.plots[a], self.plots[b])

    def _do_cut(self, left, right, source, x1, y1, x2, y2):
        if left == right:
            raise CommandError("names must differ")
        if (x1, y1) == (x2, y2):
            raise CommandError("points must differ")
        region = self.plots[source]
        half = Region()
        if not region.is_empty():
            half = left_half_plane(region, (x1, y1), (x2, y2))
        parts = intersection(region, half), difference(region, half)
        self.plots[left], self.plots[right] = parts

    def _do_hull(self, new, source):
        region = self.plots[source]
        if not region.is_empty():
            region = convex_hull(region.vertices())
        self.plots[new] = region

    def _do_move(self, new, source, dx, dy):
        self.plots[new] = self.plots[source].transformed(
            lambda p: (p[0] + dx, p[1] + dy))

    def _do_turn(self, new, source, x, y):
        self.plots[new] = self.plots[source].transformed(
            lambda p: (x - (p[1] - y), y + (p[0] - x)))

    def _do_flip(self, new, source, x):
        self.plots[new] = self.plots[source].transformed(
            lambda p: (2 * x - p[0], p[1]), mirrored=True)

    def _do_drop(self, name):
        del self.plots[name]

    def _do_show(self, name):
        region = self.plots[name]
        if region.is_empty():
            return [f"{name}: empty"]
        pieces = [signed_area(ring) > 0 for ring in region.rings]
        lines = [f"{name}: {sum(pieces)} pieces, "
                 f"{len(pieces) - sum(pieces)} holes"]
        for ring, is_piece in zip(region.rings, pieces):
            kind = "piece" if is_piece else "hole"
            lines.append(f"  {kind} {' '.join(map(format_point, ring))}")
        return lines

    def _do_area(self, name):
        region = self.plots[name]
        if region.is_empty():
            return [f"{name}: area 0"]
        low, high = region.box()
        return [f"{name}: area {region.area()}, "
                f"box {format_point(low)} to {format_point(high)}"]

    def _do_compare(self, a, b):
        for name in (a, b):
            if self.plots[name].is_empty():
                raise CommandError(f"plot {name} is empty")
        return [relation(self.plots[a], self.plots[b], a, b)]

    def _do_at(self, x, y):
        point = (x, y)
        inside = [n for n, r in self.plots.items() if r.contains_inside(point)]
        border = [n for n, r in self.plots.items() if r.on_border(point)]
        lines = [f"{label}: {', '.join(names)}"
                 for label, names in (("inside", inside), ("border", border))
                 if names]
        return lines or ["nothing here"]

    def _do_list(self):
        return [f"{name}: area {region.area()}"
                for name, region in self.plots.items()] or ["no plots"]


def main():
    # Exact results may have more digits than Python converts by default.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    land = Land()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        words = [word for word in raw.rstrip("\r").split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in land.execute(words):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
