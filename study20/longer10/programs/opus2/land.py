"""Keep plots of land as exact shapes and combine them (commands on stdin)."""

import re
import sys
from bisect import insort
from collections import defaultdict, namedtuple
from fractions import Fraction
from functools import cached_property, total_ordering

MAX_COORDINATE = 10000
MIN_CORNERS = 3
MAX_CORNERS = 100


class CommandError(Exception):
    """A command that fails; the message is shown with the line number."""


# --------------------------------------------------------------------------
# Points and exact tests
#
# All coordinates are exact fractions. Each point also carries its rounded
# coordinates. Rounding keeps the order of numbers, so two rounded values
# that differ decide a comparison; only equal ones need the exact values.


@total_ordering
class Point:
    __slots__ = ("x", "y", "near_x", "near_y", "size")

    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.near_x = float(x)
        self.near_y = float(y)
        self.size = max(abs(self.near_x), abs(self.near_y))

    def __eq__(self, other):
        return (self.near_x == other.near_x and self.near_y == other.near_y
                and self.x == other.x and self.y == other.y)

    def __lt__(self, other):
        if self.near_x != other.near_x:
            return self.near_x < other.near_x
        if self.x != other.x:
            return self.x < other.x
        if self.near_y != other.near_y:
            return self.near_y < other.near_y
        return self.y < other.y

    def __hash__(self):
        return hash((self.near_x, self.near_y))

    def __str__(self):
        return f"{self.x},{self.y}"


Edge = namedtuple("Edge", "start end")

# A bound for the relative rounding error of the quick test in side_of_line,
# with a generous margin.
ROUNDING_ERROR = 1e-13


def side_of_line(a, b, point):
    """1 if the point is to the left of the line from a to b, -1 if it is to
    the right, and 0 if it is on the line."""
    value = ((b.near_x - a.near_x) * (point.near_y - a.near_y)
             - (b.near_y - a.near_y) * (point.near_x - a.near_x))
    size = max(a.size, b.size, point.size)
    if abs(value) <= ROUNDING_ERROR * size * size:
        value = ((b.x - a.x) * (point.y - a.y)
                 - (b.y - a.y) * (point.x - a.x))
    return (value > 0) - (value < 0)


def in_box(edge, point):
    """Whether the point is in the smallest box around the edge."""
    a, b = edge
    return (min(a.x, b.x) <= point.x <= max(a.x, b.x)
            and min(a.y, b.y) <= point.y <= max(a.y, b.y))


def crossing_point(a, b, c, d):
    """The point where the lines ab and cd, which are not parallel, meet."""
    abx, aby = b.x - a.x, b.y - a.y
    cdx, cdy = d.x - c.x, d.y - c.y
    part = (((c.x - a.x) * cdy - (c.y - a.y) * cdx)
            / (abx * cdy - aby * cdx))
    return Point(a.x + part * abx, a.y + part * aby)


def common_points(first, second):
    """The points that matter where two edges meet.

    This is the point where they cross or touch or, if they have a stretch in
    common, the ends of that stretch. A point may be given more than once.
    """
    a, b = first
    c, d = second
    side_c = side_of_line(a, b, c)
    side_d = side_of_line(a, b, d)
    if side_c * side_d > 0:
        return []
    side_a = side_of_line(c, d, a)
    side_b = side_of_line(c, d, b)
    if side_a * side_b > 0:
        return []
    if side_a * side_b < 0 and side_c * side_d < 0:
        return [crossing_point(a, b, c, d)]
    points = [end for end, side in ((c, side_c), (d, side_d))
              if side == 0 and in_box(first, end)]
    points += [end for end, side in ((a, side_a), (b, side_b))
               if side == 0 and in_box(second, end)]
    return points


def double_area(points):
    """Twice the area of a closed walk, negative if it runs clockwise."""
    total = Fraction(0)
    previous = points[-1]
    for point in points:
        total += previous.x * point.y - previous.y * point.x
        previous = point
    return total


# --------------------------------------------------------------------------
# Shapes


class Shape:
    """A part of the plane, given by its border.

    The border is a list of edges with the shape on their left. Edges have no
    points in common except their ends, and where only two edges meet they
    have different directions. Shapes are never changed.
    """

    def __init__(self, edges):
        self.edges = merge_straight_edges(edges)

    @classmethod
    def from_corners(cls, corners):
        """The inside of a simple polygon, given either way round."""
        if double_area(corners) < 0:
            corners = corners[::-1]
        return cls(closed_walk(corners))

    @property
    def is_empty(self):
        return not self.edges

    @cached_property
    def area(self):
        return sum((a.x * b.y - a.y * b.x for a, b in self.edges),
                   Fraction(0)) / 2

    @cached_property
    def box(self):
        """The corners of the smallest box, bottom left and top right."""
        xs = [edge.start.x for edge in self.edges]
        ys = [edge.start.y for edge in self.edges]
        return Point(min(xs), min(ys)), Point(max(xs), max(ys))

    @cached_property
    def rings(self):
        """The rings of the border as lists of corners, in fixed order."""
        return sorted(smallest_rotation(ring)
                      for ring in walk_rings(self.edges))

    def transformed(self, function, mirrored=False):
        """The shape with all points (x, y) moved to function(x, y)."""
        moved = {edge.start: Point(*function(edge.start.x, edge.start.y))
                 for edge in self.edges}
        edges = [Edge(moved[a], moved[b]) for a, b in self.edges]
        if mirrored:
            edges = [Edge(b, a) for a, b in edges]
        return Shape(edges)

    def locate(self, point):
        """Where a point lies: "inside", "border" or "outside"."""
        for edge in self.edges:
            if side_of_line(*edge, point) == 0 and in_box(edge, point):
                return "border"
        above = sum(is_below(point, edge) for edge in self.edges
                    if spans(edge, point))
        return "inside" if above % 2 else "outside"


EMPTY = Shape.__new__(Shape)
EMPTY.edges = []


def closed_walk(points):
    """The edges from each point to the next one and back to the first."""
    return [Edge(a, b) for a, b in zip(points, points[1:] + points[:1])]


def merge_straight_edges(edges):
    """Join edges that go straight on at a point where no others meet."""
    outgoing = defaultdict(list)
    incoming = defaultdict(int)
    for edge in edges:
        outgoing[edge.start].append(edge.end)
        incoming[edge.end] += 1

    # Points in the middle of a straight line, with the point after them.
    # Two edges that meet cannot run back over each other.
    passed = {}
    for start, end in edges:
        if len(outgoing[end]) == 1 and incoming[end] == 1:
            after = outgoing[end][0]
            if side_of_line(start, end, after) == 0:
                passed[end] = after

    merged = []
    for start, end in edges:
        if start not in passed:
            while end in passed:
                end = passed[end]
            merged.append(Edge(start, end))
    return merged


def left_turn_key(before, corner, after):
    """Sorts the ways on from a corner; the largest turns most to the left.

    The key is the turn's half (right, straight on, left) and then its slope
    within the half, which grows with the angle.
    """
    dx, dy = corner.x - before.x, corner.y - before.y
    ex, ey = after.x - corner.x, after.y - corner.y
    turn = dx * ey - dy * ex
    if turn == 0:
        return 0, 0
    return (1 if turn > 0 else -1), -(dx * ex + dy * ey) / turn


def walk_rings(edges):
    """Walk along the border, always turning left as far as possible.

    Returns one list for each ring with the points where it changes its
    direction.
    """
    outgoing = defaultdict(list)
    for edge in edges:
        outgoing[edge.start].append(edge)

    rings = []
    done = set()
    for first in edges:
        if first in done:
            continue
        corners = []
        edge = first
        while edge not in done:
            done.add(edge)
            choices = outgoing[edge.end]
            if len(choices) == 1:
                following = choices[0]
            else:
                following = max(choices, key=lambda choice: left_turn_key(
                    edge.start, edge.end, choice.end))
            if side_of_line(*edge, following.end) != 0:
                corners.append(edge.end)
            edge = following
        rings.append(corners)
    return rings


def smallest_rotation(corners):
    smallest = min(corners)
    return min(corners[i:] + corners[:i]
               for i, corner in enumerate(corners) if corner == smallest)


# --------------------------------------------------------------------------
# Laying shapes over each other


def spans(edge, point):
    """Whether the vertical line through the point meets the edge.

    Of the two ends only the left one counts, so that a line through a point
    where two edges meet is not counted twice.
    """
    return (edge.start.x <= point.x) != (edge.end.x <= point.x)


def is_below(point, edge):
    """Whether the point is below an edge that spans it."""
    a, b = edge
    if point.near_y < a.near_y and point.near_y < b.near_y:
        return True
    if point.near_y > a.near_y and point.near_y > b.near_y:
        return False
    if b < a:
        a, b = b, a
    return side_of_line(a, b, point) < 0


def near_range_x(edge):
    a, b = edge.start.near_x, edge.end.near_x
    return (a, b) if a <= b else (b, a)


def meeting_edges(first_edges, second_edges):
    """Pairs of edges, one of each list, whose boxes meet.

    The edges are visited from left to right, and those that may still meet
    later ones are kept in two lists, one for each side.
    """
    events = sorted(
        ((*near_range_x(edge), side, number)
         for side, edges in enumerate((first_edges, second_edges))
         for number, edge in enumerate(edges)))
    both = (first_edges, second_edges)
    active = ([], [])
    for left, right, side, number in events:
        edge = both[side][number]
        low = min(edge.start.near_y, edge.end.near_y)
        high = max(edge.start.near_y, edge.end.near_y)
        others = active[1 - side]
        others[:] = [other for other in others if other[0] >= left]
        for _, other_low, other_high, other in others:
            if other_low <= high and low <= other_high:
                yield (edge, other) if side == 0 else (other, edge)
        active[side].append((right, low, high, edge))


def split_edges(edges, cuts):
    """Cut edges at the points that the dict gives for them."""
    pieces = []
    for edge in edges:
        if edge not in cuts:
            pieces.append(edge)
            continue
        points = sorted({edge.start, edge.end, *cuts[edge]})
        if edge.end < edge.start:
            points.reverse()
        pieces += map(Edge, points, points[1:])
    return pieces


def points_inside(points, edges):
    """For each of the points, none on an edge, whether it is inside."""
    # Going from left to right, keep the edges that the vertical line through
    # the current point may meet, ordered by their right ends.
    order = sorted(range(len(points)), key=lambda i: points[i].near_x)
    arriving = sorted(((*near_range_x(edge), i)
                       for i, edge in enumerate(edges)), reverse=True)
    active = []
    inside = [False] * len(points)
    for i in order:
        point = points[i]
        while arriving and arriving[-1][0] <= point.near_x:
            _, right, number = arriving.pop()
            insort(active, (-right, number))
        while active and -active[-1][0] < point.near_x:
            active.pop()
        above = sum(is_below(point, edges[number]) for _, number in active
                    if spans(edges[number], point))
        inside[i] = above % 2 == 1
    return inside


class Overlay:
    """Two shapes laid over each other.

    The borders of both are cut into pieces that have only ends in common.
    For each piece, "sides" tells which of the shapes lie on its left and on
    its right, looking from its smaller to its larger end:
    sides[piece] = ((first left, second left), (first right, second right)).
    """

    def __init__(self, first, second):
        cuts = defaultdict(list)
        for edge, other in meeting_edges(first.edges, second.edges):
            points = common_points(edge, other)
            if points:
                cuts[0, edge] += points
                cuts[1, other] += points

        self.pieces = []
        for number, shape in enumerate((first, second)):
            own_cuts = {edge: points for (owner, edge), points in cuts.items()
                        if owner == number}
            self.pieces.append(split_edges(shape.edges, own_cuts))

        first_sides = self._sides_of(0, first)
        second_sides = self._sides_of(1, second)
        self.sides = {
            piece: tuple(zip(first_sides[piece], second_sides[piece]))
            for piece in first_sides}

    def _sides_of(self, number, shape):
        """For all pieces, whether the shape is on the left and the right."""
        sides = {}
        for start, end in self.pieces[number]:
            if start < end:
                sides[Edge(start, end)] = (True, False)
            else:
                sides[Edge(end, start)] = (False, True)

        # The pieces of the other border lie inside or outside as a whole.
        others = [piece for piece in map(rising, self.pieces[1 - number])
                  if piece not in sides]
        middles = [Point((a.x + b.x) / 2, (a.y + b.y) / 2) for a, b in others]
        for piece, inside in zip(others, points_inside(middles, shape.edges)):
            sides[piece] = (inside, inside)
        return sides

    def combine(self, rule):
        """The shape of all places for which rule(in first, in second)."""
        edges = []
        for (start, end), (left, right) in self.sides.items():
            on_left, on_right = rule(*left), rule(*right)
            if on_left and not on_right:
                edges.append(Edge(start, end))
            elif on_right and not on_left:
                edges.append(Edge(end, start))
        return Shape(edges)

    def common_part(self):
        return self.combine(lambda in_first, in_second: in_first and in_second)

    def areas(self):
        """The set of (in first, in second) of all parts of the plane."""
        return {area for sides in self.sides.values() for area in sides}

    def borders_overlap(self):
        first, second = (set(map(rising, pieces)) for pieces in self.pieces)
        return not first.isdisjoint(second)

    def borders_touch(self):
        first, second = ({piece.start for piece in pieces}
                         for pieces in self.pieces)
        return not first.isdisjoint(second)


def rising(edge):
    """The edge in the direction from its smaller to its larger end."""
    return edge if edge.start < edge.end else Edge(edge.end, edge.start)


# --------------------------------------------------------------------------
# Making shapes


def meets_itself(corners):
    """Whether the closed line through the corners crosses or touches itself."""
    sides = closed_walk(corners)
    if any(start == end for start, end in sides):
        return True
    count = len(sides)
    for i, side in enumerate(sides):
        after = sides[(i + 1) % count]
        if side_of_line(*side, after.end) == 0 and runs_back(side, after):
            return True
        for j in range(i + 2, count):
            if (j + 1) % count != i and common_points(side, sides[j]):
                return True
    return False


def runs_back(side, after):
    """Whether a side on the same line goes back over the one before it."""
    corner = side.end
    return ((corner.x - side.start.x) * (after.end.x - corner.x)
            + (corner.y - side.start.y) * (after.end.y - corner.y)) < 0


def left_part_of_box(box, a, b):
    """The part of a box to the left of the line from a to b."""
    low, high = box
    corners = [low, Point(high.x, low.y), high, Point(low.x, high.y)]
    kept = []
    any_left = False
    for start, end in closed_walk(corners):
        side_start = side_of_line(a, b, start)
        side_end = side_of_line(a, b, end)
        if side_start >= 0:
            kept.append(start)
        if side_start > 0:
            any_left = True
        if side_start * side_end < 0:
            kept.append(crossing_point(start, end, a, b))
    return Shape.from_corners(kept) if any_left else EMPTY


def cut_shape(shape, a, b):
    """The parts of a shape to the left and to the right of a line."""
    if shape.is_empty:
        return EMPTY, EMPTY
    overlay = Overlay(shape, left_part_of_box(shape.box, a, b))
    rest = overlay.combine(lambda in_shape, on_left: in_shape and not on_left)
    return overlay.common_part(), rest


def convex_hull(shape):
    if shape.is_empty:
        return EMPTY
    points = sorted({edge.start for edge in shape.edges})

    def lower_chain(points):
        chain = []
        for point in points:
            while (len(chain) >= 2
                   and side_of_line(chain[-2], chain[-1], point) <= 0):
                chain.pop()
            chain.append(point)
        return chain[:-1]

    return Shape.from_corners(lower_chain(points) + lower_chain(points[::-1]))


# --------------------------------------------------------------------------
# Fields

NAME = re.compile(r"[a-z][a-z0-9]*")
COORDINATE = re.compile(r"(-?[0-9]+)(?:/([0-9]+))?")


def parse_name(field):
    if not NAME.fullmatch(field):
        raise CommandError(f"bad field {field}")
    return field


def parse_coordinate(field):
    match = COORDINATE.fullmatch(field)
    if match:
        above, below = int(match[1]), int(match[2] or 1)
        if below != 0 and abs(above) <= MAX_COORDINATE * below:
            return Fraction(above, below)
    raise CommandError(f"bad field {field}")


FIELD_PARSERS = {"new": parse_name, "old": parse_name,
                 "number": parse_coordinate}


# --------------------------------------------------------------------------
# Commands


class LandRegister:
    """All plots by name, in the order in which the names came up."""

    def __init__(self):
        self.plots = {}
        # Each command with the kinds of its fields: the name of a new plot,
        # the name of an old one, or a number. plot has any count of numbers.
        self.commands = {
            "plot": (self.plot, None),
            "join": (self.join, ("new", "old", "old")),
            "common": (self.common, ("new", "old", "old")),
            "minus": (self.minus, ("new", "old", "old")),
            "cut": (self.cut, ("new", "new", "old") + ("number",) * 4),
            "hull": (self.hull, ("new", "old")),
            "move": (self.move, ("new", "old", "number", "number")),
            "turn": (self.turn, ("new", "old", "number", "number")),
            "flip": (self.flip, ("new", "old", "number")),
            "drop": (self.drop, ("old",)),
            "show": (self.show, ("old",)),
            "area": (self.area, ("old",)),
            "compare": (self.compare, ("old", "old")),
            "at": (self.at, ("number", "number")),
            "list": (self.list, ()),
        }

    def execute(self, line):
        """Carry out the command in a line; returns the lines to print."""
        word, *fields = line.split()
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        command, kinds = self.commands[word]
        if kinds is None:
            corner_count, odd = divmod(len(fields) - 1, 2)
            if odd or not MIN_CORNERS <= corner_count <= MAX_CORNERS:
                raise CommandError("wrong number of fields")
            kinds = ("new",) + ("number",) * (2 * corner_count)
        if len(fields) != len(kinds):
            raise CommandError("wrong number of fields")

        values = [FIELD_PARSERS[kind](field)
                  for kind, field in zip(kinds, fields)]
        for kind, value in zip(kinds, values):
            if kind == "old" and value not in self.plots:
                raise CommandError(f"unknown plot {value}")
        return command(*values) or []

    def plot(self, name, *numbers):
        corners = [Point(x, y) for x, y in zip(numbers[::2], numbers[1::2])]
        if meets_itself(corners):
            raise CommandError("border meets itself")
        self.plots[name] = Shape.from_corners(corners)

    def combine(self, new, a, b, rule):
        self.plots[new] = Overlay(self.plots[a], self.plots[b]).combine(rule)

    def join(self, new, a, b):
        self.combine(new, a, b, lambda in_a, in_b: in_a or in_b)

    def common(self, new, a, b):
        self.combine(new, a, b, lambda in_a, in_b: in_a and in_b)

    def minus(self, new, a, b):
        self.combine(new, a, b, lambda in_a, in_b: in_a and not in_b)

    def cut(self, left, right, a, x1, y1, x2, y2):
        if left == right:
            raise CommandError("names must differ")
        start, end = Point(x1, y1), Point(x2, y2)
        if start == end:
            raise CommandError("points must differ")
        parts = cut_shape(self.plots[a], start, end)
        self.plots[left], self.plots[right] = parts

    def hull(self, new, a):
        self.plots[new] = convex_hull(self.plots[a])

    def move(self, new, a, dx, dy):
        self.plots[new] = self.plots[a].transformed(
            lambda x, y: (x + dx, y + dy))

    def turn(self, new, a, center_x, center_y):
        self.plots[new] = self.plots[a].transformed(
            lambda x, y: (center_x - (y - center_y), center_y + (x - center_x)))

    def flip(self, new, a, axis_x):
        self.plots[new] = self.plots[a].transformed(
            lambda x, y: (2 * axis_x - x, y), mirrored=True)

    def drop(self, name):
        del self.plots[name]

    def show(self, name):
        shape = self.plots[name]
        if shape.is_empty:
            return [f"{name}: empty"]
        kinds = ["piece" if double_area(ring) > 0 else "hole"
                 for ring in shape.rings]
        output = [f"{name}: {kinds.count('piece')} pieces, "
                  f"{kinds.count('hole')} holes"]
        for kind, ring in zip(kinds, shape.rings):
            output.append(f"  {kind} " + " ".join(map(str, ring)))
        return output

    def area(self, name):
        shape = self.plots[name]
        if shape.is_empty:
            return [f"{name}: area 0"]
        low, high = shape.box
        return [f"{name}: area {shape.area}, box {low} to {high}"]

    def compare(self, a, b):
        for name in (a, b):
            if self.plots[name].is_empty:
                raise CommandError(f"plot {name} is empty")
        overlay = Overlay(self.plots[a], self.plots[b])
        areas = overlay.areas()
        only_a = (True, False) in areas
        only_b = (False, True) in areas
        if not only_a and not only_b:
            return ["equal"]
        if not only_a:
            return [f"{a} inside {b}"]
        if not only_b:
            return [f"{b} inside {a}"]
        if (True, True) in areas:
            return [f"overlap, area {overlay.common_part().area}"]
        if overlay.borders_overlap():
            return ["share a border"]
        if overlay.borders_touch():
            return ["touch"]
        return ["apart"]

    def at(self, x, y):
        point = Point(x, y)
        names = {"inside": [], "border": [], "outside": []}
        for name, shape in self.plots.items():
            names[shape.locate(point)].append(name)
        output = [f"{where}: " + ", ".join(names[where])
                  for where in ("inside", "border") if names[where]]
        return output or ["nothing here"]

    def list(self):
        return [f"{name}: area {shape.area}"
                for name, shape in self.plots.items()] or ["no plots"]


def main():
    sys.set_int_max_str_digits(0)  # exact results may have many digits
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
