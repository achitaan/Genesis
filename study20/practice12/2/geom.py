"""A two-dimensional geometry kernel that computes with exact rationals.

Shapes are named and stored; queries print exact results.  Lengths are kept as
square roots in lowest terms, so nothing is ever rounded.

    point P X Y              segment S P Q          line L P Q
    circle C CENTER RSQUARED polygon G P Q R ...    hull G P Q R ...
    meet NAME NAME           distance NAME NAME     contains G P
    area G                   perimeter G
    move NEW OLD DX DY       turn NEW OLD CENTER QUARTERS
    mirror NEW OLD LINE      show NAME
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import reduce
from itertools import pairwise
from typing import NamedTuple


class GeometryError(ValueError):
    """The request has no valid geometric meaning."""


# --------------------------------------------------------------------------
# Numbers


class Surd:
    """A sum of rational multiples of square roots of squarefree integers."""

    __slots__ = ("terms",)

    def __init__(self, terms: dict[int, Fraction] | None = None) -> None:
        self.terms = {root: c for root, c in (terms or {}).items() if c}

    @classmethod
    def sqrt(cls, value: Fraction) -> Surd:
        if value < 0:
            raise GeometryError("square root of a negative number")
        # sqrt(p/q) == sqrt(p*q)/q; move square factors out of the radicand.
        radicand, outside = value.numerator * value.denominator, 1
        factor = 2
        while factor * factor <= radicand:
            while radicand % (factor * factor) == 0:
                radicand //= factor * factor
                outside *= factor
            factor += 1
        return cls({radicand: Fraction(outside, value.denominator)}) if value else cls()

    def __add__(self, other: Surd) -> Surd:
        merged = dict(self.terms)
        for root, coefficient in other.terms.items():
            merged[root] = merged.get(root, Fraction(0)) + coefficient
        return Surd(merged)

    def __mul__(self, factor: Fraction) -> Surd:
        return Surd({root: c * factor for root, c in self.terms.items()})

    def __str__(self) -> str:
        parts = []
        for root, coefficient in sorted(self.terms.items()):
            if root == 1:
                parts.append(str(coefficient))
            elif coefficient == 1:
                parts.append(f"sqrt({root})")
            else:
                parts.append(f"{coefficient}*sqrt({root})")
        return " + ".join(parts) or "0"


# --------------------------------------------------------------------------
# Shapes


class Point(NamedTuple):
    x: Fraction
    y: Fraction

    def __add__(self, other: Point) -> Point:  # type: ignore[override]
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Point) -> Point:
        return Point(self.x - other.x, self.y - other.y)

    def __mul__(self, factor: Fraction) -> Point:  # type: ignore[override]
        return Point(self.x * factor, self.y * factor)

    def dot(self, other: Point) -> Fraction:
        return self.x * other.x + self.y * other.y

    def cross(self, other: Point) -> Fraction:
        return self.x * other.y - self.y * other.x

    @property
    def norm2(self) -> Fraction:
        return self.dot(self)

    def __str__(self) -> str:
        return f"({self.x}, {self.y})"


def orientation(a: Point, b: Point, c: Point) -> int:
    """1 for a left turn, -1 for a right turn, 0 for collinear points."""
    turn = (b - a).cross(c - a)
    return (turn > 0) - (turn < 0)


type Transform = Callable[[Point], Point]


@dataclass(frozen=True)
class Line:
    a: Point
    b: Point

    bounded = False

    def __post_init__(self) -> None:
        if self.a == self.b:
            raise GeometryError(f"a {type(self).__name__.lower()} needs two distinct points")

    @property
    def direction(self) -> Point:
        return self.b - self.a

    def at(self, t: Fraction) -> Point:
        return self.a + self.direction * t

    def parameter(self, point: Point) -> Fraction:
        """Position of the projection of ``point``: 0 at ``a``, 1 at ``b``."""
        return (point - self.a).dot(self.direction) / self.direction.norm2

    def admits(self, t: Fraction) -> bool:
        return not self.bounded or 0 <= t <= 1

    def contains(self, point: Point) -> bool:
        return orientation(self.a, self.b, point) == 0 and self.admits(self.parameter(point))

    def closest(self, point: Point) -> Point:
        t = self.parameter(point)
        return self.at(min(max(t, Fraction(0)), Fraction(1)) if self.bounded else t)

    def mapped(self, transform: Transform) -> Line:
        return type(self)(transform(self.a), transform(self.b))

    def __str__(self) -> str:
        dx, dy = self.direction
        a, b, c = dy, -dx, dy * self.a.x - dx * self.a.y
        scale = math.lcm(*(n.denominator for n in (a, b, c)))
        shared = math.gcd(*(int(n * scale) for n in (a, b, c)))
        if (a, b) < (0, 0):
            shared = -shared
        a, b, c = (n * scale / shared for n in (a, b, c))
        return f"line {a}x {'-' if b < 0 else '+'} {abs(b)}y = {c}"


@dataclass(frozen=True)
class Segment(Line):
    bounded = True

    def __str__(self) -> str:
        return f"segment {self.a} to {self.b}"


@dataclass(frozen=True)
class Circle:
    center: Point
    radius2: Fraction

    def __post_init__(self) -> None:
        if self.radius2 <= 0:
            raise GeometryError("squared radius must be positive")

    def mapped(self, transform: Transform) -> Circle:
        return Circle(transform(self.center), self.radius2)  # isometries only

    def __str__(self) -> str:
        return f"circle at {self.center} radius {Surd.sqrt(self.radius2)}"


@dataclass(frozen=True)
class Polygon:
    """A simple polygon, normalised to counterclockwise order."""

    vertices: tuple[Point, ...]

    @classmethod
    def build(cls, vertices: Iterable[Point]) -> Polygon:
        points = tuple(vertices)
        if len(points) < 3 or len(set(points)) != len(points):
            raise GeometryError("a polygon needs at least three distinct vertices")
        polygon = cls(points)
        if polygon._self_intersects():
            raise GeometryError("polygon edges cross each other")
        if polygon.signed_area == 0:
            raise GeometryError("polygon has no area")
        return polygon if polygon.signed_area > 0 else cls(points[::-1])

    @property
    def edges(self) -> list[Segment]:
        return [Segment(a, b) for a, b in pairwise((*self.vertices, self.vertices[0]))]

    @property
    def signed_area(self) -> Fraction:
        return sum((e.a.cross(e.b) for e in self.edges), Fraction(0)) / 2

    @property
    def perimeter(self) -> Surd:
        return reduce(Surd.__add__, (Surd.sqrt(e.direction.norm2) for e in self.edges))

    @property
    def is_convex(self) -> bool:
        ring = (*self.vertices, *self.vertices[:2])
        return all(orientation(*ring[i:i + 3]) >= 0 for i in range(len(self.vertices)))

    def _self_intersects(self) -> bool:
        edges = self.edges
        for i, first in enumerate(edges):
            for j in range(i + 1, len(edges)):
                hits = meet_lines(first, edges[j])
                adjacent = j == i + 1 or (i == 0 and j == len(edges) - 1)
                if isinstance(hits, Segment) or (hits and not adjacent):
                    return True
        return False

    def locate(self, point: Point) -> str:
        if any(edge.contains(point) for edge in self.edges):
            return "boundary"
        inside = False
        for a, b in ((e.a, e.b) for e in self.edges):
            if (a.y > point.y) != (b.y > point.y):
                inside ^= point.x < a.x + (point.y - a.y) * (b.x - a.x) / (b.y - a.y)
        return "inside" if inside else "outside"

    def mapped(self, transform: Transform) -> Polygon:
        return Polygon.build(map(transform, self.vertices))

    def __str__(self) -> str:
        kind = "convex" if self.is_convex else "concave"
        return f"{kind} polygon " + " ".join(map(str, self.vertices))


type Shape = Point | Line | Circle | Polygon


def meet_lines(first: Line, second: Line) -> list[Point] | Line:
    """Common points of two lines or segments; a Line result is an overlap."""
    cross = first.direction.cross(second.direction)
    offset = second.a - first.a
    if cross:
        t = offset.cross(second.direction) / cross
        u = offset.cross(first.direction) / cross
        return [first.at(t)] if first.admits(t) and second.admits(u) else []
    if offset.cross(first.direction):
        return []
    if not first.bounded:
        return second
    if not second.bounded:
        return first
    low, high = sorted((first.parameter(second.a), first.parameter(second.b)))
    low, high = max(low, Fraction(0)), min(high, Fraction(1))
    if low > high:
        return []
    return [first.at(low)] if low == high else Segment(first.at(low), first.at(high))


def exact_root(value: Fraction) -> Fraction | None:
    top, bottom = math.isqrt(value.numerator), math.isqrt(value.denominator)
    root = Fraction(top, bottom)
    return root if root * root == value else None


def meet_circle(line: Line, circle: Circle) -> list[Point]:
    middle = line.parameter(circle.center)
    gap2 = (line.at(middle) - circle.center).norm2
    if gap2 > circle.radius2:
        return []
    half = exact_root((circle.radius2 - gap2) / line.direction.norm2)
    if half is None:
        raise GeometryError("the intersection points are irrational")
    return [line.at(t) for t in sorted({middle - half, middle + half}) if line.admits(t)]


def convex_hull(points: Iterable[Point]) -> Polygon:
    ordered = sorted(set(points))

    def chain(sequence: Iterable[Point]) -> list[Point]:
        kept: list[Point] = []
        for point in sequence:
            while len(kept) >= 2 and orientation(kept[-2], kept[-1], point) <= 0:
                kept.pop()
            kept.append(point)
        return kept[:-1]

    return Polygon.build(chain(ordered) + chain(reversed(ordered)))


# --------------------------------------------------------------------------
# Command interpreter


def number(text: str) -> Fraction:
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise GeometryError(f"'{text}' is not a number") from None


class Kernel:
    """Named shapes plus one ``do_`` method per command."""

    def __init__(self) -> None:
        self.shapes: dict[str, Shape] = {}

    def execute(self, line: str) -> Iterable[str]:
        verb, *args = line.split()
        handler = getattr(self, f"do_{verb}", None)
        if handler is None:
            raise GeometryError(f"unknown command '{verb}'")
        code = handler.__code__
        expected = code.co_argcount - 1
        variadic = bool(code.co_flags & 0x04)
        if len(args) < expected or (len(args) > expected and not variadic):
            more = "at least " if variadic else ""
            raise GeometryError(f"{verb} needs {more}{expected} arguments")
        return handler(*args)

    def get[S](self, name: str, *kinds: type[S]) -> S:
        if name not in self.shapes:
            raise GeometryError(f"no shape named {name}")
        shape = self.shapes[name]
        if kinds and not isinstance(shape, kinds):
            wanted = " or ".join(kind.__name__.lower() for kind in kinds)
            raise GeometryError(f"{name} is not a {wanted}")
        return shape  # type: ignore[return-value]

    def points(self, names: Sequence[str]) -> list[Point]:
        return [self.get(name, Point) for name in names]

    def store(self, name: str, shape: Shape) -> list[str]:
        self.shapes[name] = shape
        return [f"{name} = {shape}"]

    def do_point(self, name: str, x: str, y: str) -> list[str]:
        return self.store(name, Point(number(x), number(y)))

    def do_segment(self, name: str, a: str, b: str) -> list[str]:
        return self.store(name, Segment(*self.points([a, b])))

    def do_line(self, name: str, a: str, b: str) -> list[str]:
        return self.store(name, Line(*self.points([a, b])))

    def do_circle(self, name: str, center: str, radius2: str) -> list[str]:
        return self.store(name, Circle(self.get(center, Point), number(radius2)))

    def do_polygon(self, name: str, *corners: str) -> list[str]:
        return self.store(name, Polygon.build(self.points(corners)))

    def do_hull(self, name: str, *members: str) -> list[str]:
        return self.store(name, convex_hull(self.points(members)))

    def do_meet(self, left: str, right: str) -> Iterator[str]:
        first, second = self.get(left, Line, Circle), self.get(right, Line, Circle)
        if isinstance(first, Circle):
            first, second = second, first
        match first, second:
            case Circle(), Circle():
                raise GeometryError("meeting two circles is not supported")
            case Line(), Circle():
                result = meet_circle(first, second)
            case _:
                result = meet_lines(first, second)
        if isinstance(result, Line):
            yield f"overlap: {result}"
        else:
            yield "meet: " + (" ".join(map(str, result)) or "nothing")

    def do_distance(self, left: str, right: str) -> Iterator[str]:
        first, second = self.get(left, Point, Line), self.get(right, Point, Line)
        if isinstance(first, Line):
            first, second = second, first
        if isinstance(first, Line):
            raise GeometryError("distance needs at least one point")
        nearest = second.closest(first) if isinstance(second, Line) else second
        yield f"distance: {Surd.sqrt((nearest - first).norm2)}, nearest {nearest}"

    def do_area(self, name: str) -> Iterator[str]:
        shape = self.get(name, Polygon, Circle)
        exact = f"{shape.radius2}*pi" if isinstance(shape, Circle) else shape.signed_area
        yield f"area: {exact}"

    def do_perimeter(self, name: str) -> Iterator[str]:
        yield f"perimeter: {self.get(name, Polygon).perimeter}"

    def do_contains(self, name: str, point: str) -> Iterator[str]:
        yield f"{point} is {self.get(name, Polygon).locate(self.get(point, Point))}"

    def transform(self, new: str, old: str, function: Transform) -> list[str]:
        shape = self.get(old)
        moved = function(shape) if isinstance(shape, Point) else shape.mapped(function)
        return self.store(new, moved)

    def do_move(self, new: str, old: str, dx: str, dy: str) -> list[str]:
        offset = Point(number(dx), number(dy))
        return self.transform(new, old, lambda p: p + offset)

    def do_turn(self, new: str, old: str, center: str, quarters: str) -> list[str]:
        pivot, count = self.get(center, Point), number(quarters)
        if count.denominator != 1:
            raise GeometryError("only whole quarter turns are exact")

        def rotate(point: Point) -> Point:
            offset = point - pivot
            for _ in range(int(count) % 4):
                offset = Point(-offset.y, offset.x)
            return pivot + offset

        return self.transform(new, old, rotate)

    def do_mirror(self, new: str, old: str, axis: str) -> list[str]:
        line = self.get(axis, Line)
        return self.transform(new, old, lambda p: line.at(line.parameter(p)) * 2 - p)

    def do_show(self, name: str) -> Iterator[str]:
        yield str(self.get(name))


def main() -> None:
    kernel = Kernel()
    for raw in sys.stdin:
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        print(f"> {line}")
        try:
            for output in kernel.execute(line):
                print(f"  {output}")
        except GeometryError as error:
            print(f"  error: {error}")


if __name__ == "__main__":
    main()
