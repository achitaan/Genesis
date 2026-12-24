"""Keep plots of land as exact shapes on a flat map and combine them.

Reads commands from standard input and prints their results.

All coordinates are Fractions and a point is a pair (x, y). The border of a plot
is a list of rings that are walked with the plot on the left hand. Plots are
combined by cutting both borders into segments that meet only at their ends and
keeping those that have the result on exactly one side.
"""

import re
import sys
from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from math import ceil, floor

MIN_CORNERS = 3
MAX_CORNERS = 100
MAX_COORDINATE = 10000


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print."""


# ---------------------------------------------------------------------------
# Points and sides

def cross(o, a, b):
    """Positive if b lies to the left of the line from o through a."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def runs_on(a, b, c):
    """Whether the way a, b, c goes straight on at b (if it is no turn back)."""
    return cross(a, b, c) == 0


def turns_back(a, b, c):
    """Whether the way a, b, c goes back at b over the side it came from."""
    return (cross(a, b, c) == 0
            and (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0)


class Side:
    """A directed stretch of border with a surrounding box of whole numbers.

    The box may be a little too large. It serves to rule out most pairs of
    sides quickly, without calculating with fractions.
    """

    __slots__ = ("start", "end", "west", "east", "south", "north")

    def __init__(self, start, end):
        self.start = start
        self.end = end
        self.west = floor(min(start[0], end[0]))
        self.east = ceil(max(start[0], end[0]))
        self.south = floor(min(start[1], end[1]))
        self.north = ceil(max(start[1], end[1]))

    def near(self, other):
        return (self.west <= other.east and other.west <= self.east
                and self.south <= other.north and other.south <= self.north)

    def spans(self, point):
        """Whether a point of the line through the side lies on the side."""
        (ax, ay), (bx, by) = self.start, self.end
        x, y = point
        return min(ax, bx) <= x <= max(ax, bx) and min(ay, by) <= y <= max(ay, by)

    def has_point(self, point):
        return self.spans(point) and cross(self.start, self.end, point) == 0


def common_points(side, other):
    """The points two sides share; for a common stretch, its two ends."""
    if not side.near(other):
        return []
    a, b = side.start, side.end
    c, d = other.start, other.end
    c_offset, d_offset = cross(a, b, c), cross(a, b, d)
    if c_offset * d_offset > 0:
        return []
    if c_offset == 0 and d_offset == 0:
        return list({p for p in (c, d) if side.spans(p)}
                    | {p for p in (a, b) if other.spans(p)})
    a_offset, b_offset = cross(c, d, a), cross(c, d, b)
    if a_offset * b_offset > 0:
        return []
    for offset, point in ((c_offset, c), (d_offset, d), (a_offset, a), (b_offset, b)):
        if offset == 0:
            return [point]
    part = a_offset / (a_offset - b_offset)
    return [(a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part)]


# ---------------------------------------------------------------------------
# Rings

def leftmost(previous, point, choices):
    """The point among choices to which the way turns most to the left."""

    def sector(target):
        offset = cross(previous, point, target)
        return 0 if offset > 0 else 1 if offset == 0 else 2

    best = choices[0]
    for target in choices[1:]:
        if (sector(target) < sector(best)
                or sector(target) == sector(best) and cross(point, best, target) > 0):
            best = target
    return best


def trace_rings(segments):
    """Join directed segments that meet only at their ends to rings.

    Points in the middle of a straight line are left out, except where the
    border touches itself: so the sides of a plot meet only at their ends too.
    """
    ways = defaultdict(list)
    for start, end in segments:
        ways[start].append(end)
    touching = {point for point, ends in ways.items() if len(ends) > 1}
    unused = dict.fromkeys(segments)
    rings = []
    while unused:
        segment = next(iter(unused))
        ring = []
        while segment in unused:
            del unused[segment]
            start, end = segment
            ring.append(start)
            choices = ways[end]
            following = (choices[0] if len(choices) == 1
                         else leftmost(start, end, choices))
            segment = (end, following)
        rings.append(drop_straight_points(ring, touching))
    return rings


def drop_straight_points(ring, keep=frozenset()):
    return [point for i, point in enumerate(ring)
            if point in keep
            or not runs_on(ring[i - 1], point, ring[(i + 1) % len(ring)])]


def signed_area(ring):
    """The area of a ring, negative if it runs clockwise."""
    return sum((a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])),
               Fraction(0)) / 2


def smallest_rotation(ring):
    """The ring as the smallest list of corners among all possible starts."""
    first = min(ring)
    return min(ring[i:] + ring[:i] for i, point in enumerate(ring) if point == first)


# ---------------------------------------------------------------------------
# Regions

class Plot:
    """A part of the plane, given by the rings of its border."""

    def __init__(self, rings=()):
        self.rings = list(rings)
        self.sides = [Side(a, b) for ring in self.rings
                      for a, b in zip(ring, ring[1:] + ring[:1])]
        self.area = sum(map(signed_area, self.rings), Fraction(0))

    @classmethod
    def from_corners(cls, corners):
        """The plot inside a border; a CommandError if this meets itself."""
        if border_meets_itself(corners):
            raise CommandError("border meets itself")
        ring = drop_straight_points(corners)
        return cls([ring if signed_area(ring) > 0 else ring[::-1]])

    @property
    def is_empty(self):
        return not self.rings

    def points(self):
        return [point for ring in self.rings for point in ring]

    def box(self):
        """The corners of the smallest box around a plot that is not empty."""
        xs, ys = zip(*self.points())
        return (min(xs), min(ys)), (max(xs), max(ys))

    def on_border(self, point):
        return any(side.has_point(point) for side in self.sides)

    def contains(self, point):
        """Whether a point that is not on the border lies inside."""
        x, y = point
        column, row = floor(x), floor(y)
        inside = False
        for side in self.sides:
            # Count the sides directly to the north of the point.
            if side.west <= column <= side.east and side.north >= row:
                a, b = side.start, side.end
                if a[0] > b[0]:
                    a, b = b, a
                if (a[0] <= x < b[0]
                        and (side.south > row or cross(a, b, point) < 0)):
                    inside = not inside
        return inside

    def corner_rings(self):
        """The rings with their real corners only, in the order of show."""
        return sorted(smallest_rotation(drop_straight_points(ring))
                      for ring in self.rings)

    def transformed(self, function, mirrored=False):
        step = -1 if mirrored else 1
        return Plot([function(x, y) for x, y in ring[::step]] for ring in self.rings)

    def hull(self):
        if self.is_empty:
            return Plot()
        points = sorted(set(self.points()))
        return Plot([half_hull(points) + half_hull(points[::-1])])


def half_hull(points):
    """The hull of sorted points on the right of the way, without its end."""
    chain = []
    for point in points:
        while len(chain) > 1 and cross(chain[-2], chain[-1], point) <= 0:
            chain.pop()
        chain.append(point)
    return chain[:-1]


def border_meets_itself(corners):
    count = len(corners)
    for i in range(count):
        a, b, c = corners[i - 2], corners[i - 1], corners[i]
        if b == c or turns_back(a, b, c):
            return True
    sides = [Side(corners[i], corners[(i + 1) % count]) for i in range(count)]
    return any(common_points(sides[i], sides[j])
               for i, j in combinations(range(count), 2)
               if j - i not in (1, count - 1))


class HalfPlane:
    """What lies to the left of a line.

    It has only one side, a piece of the line long enough to cross a given box.
    """

    def __init__(self, first, second, box):
        self.first = first
        self.second = second
        axis = 0 if first[0] != second[0] else 1
        low, high = box[0][axis] - 1, box[1][axis] + 1
        if first[axis] > second[axis]:
            low, high = high, low
        self.sides = [Side(self.point_at(axis, low), self.point_at(axis, high))]

    def point_at(self, axis, value):
        """The point of the line with this x (axis 0) or y (axis 1)."""
        a, b = self.first, self.second
        part = (value - a[axis]) / (b[axis] - a[axis])
        return a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part

    def contains(self, point):
        return cross(self.first, self.second, point) > 0


class Overlay:
    """Two regions laid on each other, with their borders cut where they meet."""

    def __init__(self, a, b):
        self.a = a
        self.b = b
        cuts_a = [[] for _ in a.sides]
        cuts_b = [[] for _ in b.sides]
        for side, cuts in zip(a.sides, cuts_a):
            for other, other_cuts in zip(b.sides, cuts_b):
                points = common_points(side, other)
                cuts += points
                other_cuts += points
        self.segments_a = self.cut_sides(a.sides, cuts_a)
        self.segments_b = self.cut_sides(b.sides, cuts_b)
        self.cover = [
            (segment, self.sides_covered(segment, self.segments_a, a),
             self.sides_covered(segment, self.segments_b, b))
            for segment in {**self.segments_a, **self.segments_b}]

    @staticmethod
    def cut_sides(sides, cuts):
        """The segments of a border as a dict.

        A segment (p, q) has p < q. Its value says whether the region lies to
        the left of the way from p to q; otherwise it lies to the right.
        """
        segments = {}
        for side, points in zip(sides, cuts):
            stops = sorted({side.start, side.end, *points})
            for segment in zip(stops, stops[1:]):
                segments[segment] = side.start < side.end
        return segments

    @staticmethod
    def sides_covered(segment, own_segments, region):
        """Whether the region covers the left and the right of a segment."""
        if segment in own_segments:
            on_left = own_segments[segment]
            return on_left, not on_left
        (ax, ay), (bx, by) = segment
        inside = region.contains(((ax + bx) / 2, (ay + by) / 2))
        return inside, inside

    def select(self, rule):
        """The plot of all places for which rule(in a, in b) is true."""
        chosen = []
        for (p, q), (left_a, right_a), (left_b, right_b) in self.cover:
            left, right = rule(left_a, left_b), rule(right_a, right_b)
            if left != right:
                chosen.append((p, q) if left else (q, p))
        return Plot(trace_rings(chosen))

    def union(self):
        return self.select(lambda a, b: a or b)

    def intersection(self):
        return self.select(lambda a, b: a and b)

    def difference(self):
        return self.select(lambda a, b: a and not b)

    def reverse_difference(self):
        return self.select(lambda a, b: b and not a)

    def borders_share_stretch(self):
        return not self.segments_a.keys().isdisjoint(self.segments_b)

    def borders_share_point(self):
        ends_a = {point for segment in self.segments_a for point in segment}
        ends_b = {point for segment in self.segments_b for point in segment}
        return not ends_a.isdisjoint(ends_b)


# ---------------------------------------------------------------------------
# Reading fields

NAME = re.compile("[a-z][a-z0-9]*")
COORDINATE = re.compile("(-?[0-9]+)(?:/([0-9]+))?")


def parse_name(field):
    if not NAME.fullmatch(field):
        raise CommandError(f"bad field {field}")
    return field


def parse_coordinate(field):
    match = COORDINATE.fullmatch(field)
    if match:
        numerator, denominator = int(match[1]), int(match[2] or 1)
        if denominator and abs(numerator) <= MAX_COORDINATE * denominator:
            return Fraction(numerator, denominator)
    raise CommandError(f"bad field {field}")


def point_text(point):
    return f"{point[0]},{point[1]}"


# ---------------------------------------------------------------------------
# Commands

class LandRegister:
    """All plots by name, in the order in which their names came up."""

    def __init__(self):
        self.plots = {}
        # command: (function, kinds of its fields); N is a name, C a coordinate
        self.commands = {
            "join": (self.join, "NNN"),
            "common": (self.common, "NNN"),
            "minus": (self.minus, "NNN"),
            "cut": (self.cut, "NNNCCCC"),
            "hull": (self.hull, "NN"),
            "move": (self.move, "NNCC"),
            "turn": (self.turn, "NNCC"),
            "flip": (self.flip, "NNC"),
            "drop": (self.drop, "N"),
            "show": (self.show, "N"),
            "area": (self.area, "N"),
            "compare": (self.compare, "NN"),
            "at": (self.at, "CC"),
            "list": (self.list, ""),
        }

    def execute(self, line):
        """Carry out a line that is not blank; returns the lines to print."""
        word, *fields = line.split()
        if word == "plot":
            function = self.plot
            corners = min(max(len(fields) // 2, MIN_CORNERS), MAX_CORNERS)
            kinds = "N" + "CC" * corners
        elif word in self.commands:
            function, kinds = self.commands[word]
        else:
            raise CommandError(f"unknown command {word}")
        if len(fields) != len(kinds):
            raise CommandError("wrong number of fields")
        values = [parse_name(field) if kind == "N" else parse_coordinate(field)
                  for field, kind in zip(fields, kinds)]
        return function(*values) or []

    def find(self, name):
        if name not in self.plots:
            raise CommandError(f"unknown plot {name}")
        return self.plots[name]

    def overlay(self, a, b):
        return Overlay(self.find(a), self.find(b))

    def plot(self, name, *numbers):
        corners = list(zip(numbers[::2], numbers[1::2]))
        self.plots[name] = Plot.from_corners(corners)

    def join(self, new, a, b):
        self.plots[new] = self.overlay(a, b).union()

    def common(self, new, a, b):
        self.plots[new] = self.overlay(a, b).intersection()

    def minus(self, new, a, b):
        self.plots[new] = self.overlay(a, b).difference()

    def cut(self, left, right, name, x1, y1, x2, y2):
        plot = self.find(name)
        if left == right:
            raise CommandError("names must differ")
        if (x1, y1) == (x2, y2):
            raise CommandError("points must differ")
        if plot.is_empty:
            self.plots[left] = self.plots[right] = plot
            return
        overlay = Overlay(plot, HalfPlane((x1, y1), (x2, y2), plot.box()))
        self.plots[left] = overlay.intersection()
        self.plots[right] = overlay.difference()

    def hull(self, new, name):
        self.plots[new] = self.find(name).hull()

    def move(self, new, name, dx, dy):
        self.plots[new] = self.find(name).transformed(lambda x, y: (x + dx, y + dy))

    def turn(self, new, name, cx, cy):
        self.plots[new] = self.find(name).transformed(
            lambda x, y: (cx - (y - cy), cy + (x - cx)))

    def flip(self, new, name, axis):
        self.plots[new] = self.find(name).transformed(
            lambda x, y: (2 * axis - x, y), mirrored=True)

    def drop(self, name):
        self.find(name)
        del self.plots[name]

    def show(self, name):
        plot = self.find(name)
        if plot.is_empty:
            return [f"{name}: empty"]
        lines = []
        pieces = 0
        for ring in plot.corner_rings():
            is_piece = signed_area(ring) > 0
            pieces += is_piece
            kind = "piece" if is_piece else "hole"
            lines.append(f"  {kind} {' '.join(map(point_text, ring))}")
        return [f"{name}: {pieces} pieces, {len(lines) - pieces} holes"] + lines

    def area(self, name):
        plot = self.find(name)
        if plot.is_empty:
            return [f"{name}: area 0"]
        low, high = plot.box()
        return [f"{name}: area {plot.area}, "
                f"box {point_text(low)} to {point_text(high)}"]

    def compare(self, a, b):
        overlay = self.overlay(a, b)
        for name in (a, b):
            if self.plots[name].is_empty:
                raise CommandError(f"plot {name} is empty")
        a_inside = overlay.difference().is_empty
        b_inside = overlay.reverse_difference().is_empty
        if a_inside and b_inside:
            return ["equal"]
        if a_inside:
            return [f"{a} inside {b}"]
        if b_inside:
            return [f"{b} inside {a}"]
        common = overlay.intersection()
        if not common.is_empty:
            return [f"overlap, area {common.area}"]
        if overlay.borders_share_stretch():
            return ["share a border"]
        if overlay.borders_share_point():
            return ["touch"]
        return ["apart"]

    def at(self, x, y):
        point = (x, y)
        inside, border = [], []
        for name, plot in self.plots.items():
            if plot.on_border(point):
                border.append(name)
            elif plot.contains(point):
                inside.append(name)
        lines = [f"{title}: {', '.join(names)}"
                 for title, names in (("inside", inside), ("border", border)) if names]
        return lines or ["nothing here"]

    def list(self):
        return [f"{name}: area {plot.area}"
                for name, plot in self.plots.items()] or ["no plots"]


def main():
    sys.set_int_max_str_digits(0)   # exact numbers may become very long
    register = LandRegister()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = register.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
