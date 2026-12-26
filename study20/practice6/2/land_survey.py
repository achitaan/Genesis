"""Answer questions about land parcels given as integer-coordinate polygons.

    parcel NAME x,y x,y x,y ...
    landmark NAME x,y
    area NAME            exact area, perimeter and lattice point counts
    hull NAME...         convex hull of all corners of the named parcels
    locate LANDMARK      which parcels contain it
    overlap A B          whether two parcels share any ground
    nearest              the closest pair of landmarks
    fence NAME           length of fence still needed if shared sides count once
    report
All geometry is done in integers or Fractions; only lengths are floating point.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from inspect import signature
from itertools import chain, combinations
from math import dist, fsum, gcd, inf
from typing import Callable, Iterable, NamedTuple, Sequence


class Point(NamedTuple):
    x: int
    y: int

    def __str__(self) -> str:
        return f"({self.x},{self.y})"


Segment = tuple[Point, Point]


class SurveyError(Exception):
    pass


def cross(o: Point, a: Point, b: Point) -> int:
    return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)


def sign(value: int) -> int:
    return (value > 0) - (value < 0)


def on_segment(p: Point, segment: Segment) -> bool:
    a, b = segment
    return (
        cross(a, b, p) == 0
        and min(a.x, b.x) <= p.x <= max(a.x, b.x)
        and min(a.y, b.y) <= p.y <= max(a.y, b.y)
    )


def segments_touch(first: Segment, second: Segment) -> bool:
    a, b = first
    c, d = second
    if sign(cross(a, b, c)) * sign(cross(a, b, d)) < 0 and \
            sign(cross(c, d, a)) * sign(cross(c, d, b)) < 0:
        return True
    return any(on_segment(p, second) for p in first) or \
        any(on_segment(p, first) for p in second)


@dataclass(frozen=True)
class Parcel:
    name: str
    corners: tuple[Point, ...]

    @cached_property
    def sides(self) -> list[Segment]:
        return list(zip(self.corners, self.corners[1:] + self.corners[:1]))

    @cached_property
    def doubled_area(self) -> int:
        return sum(a.x * b.y - b.x * a.y for a, b in self.sides)

    @property
    def area(self) -> Fraction:
        return Fraction(abs(self.doubled_area), 2)

    @property
    def perimeter(self) -> float:
        return fsum(dist(a, b) for a, b in self.sides)

    @property
    def boundary_points(self) -> int:
        return sum(gcd(b.x - a.x, b.y - a.y) for a, b in self.sides)

    @property
    def interior_points(self) -> int:
        # Pick's theorem: A = i + b/2 - 1
        return (abs(self.doubled_area) - self.boundary_points) // 2 + 1

    @property
    def convex(self) -> bool:
        turns = {
            sign(cross(a, b, c))
            for (a, b), (_, c) in zip(self.sides, self.sides[1:] + self.sides[:1])
        }
        return len(turns - {0}) == 1

    def validate(self) -> None:
        if len(self.corners) < 3:
            raise SurveyError(f"{self.name} needs at least three corners")
        if len(set(self.corners)) != len(self.corners):
            raise SurveyError(f"{self.name} repeats a corner")
        if self.doubled_area == 0:
            raise SurveyError(f"{self.name} has no area")
        count = len(self.sides)
        for i, j in combinations(range(count), 2):
            first, second = self.sides[i], self.sides[j]
            adjacent = j - i == 1 or (i == 0 and j == count - 1)
            if not adjacent:
                if segments_touch(first, second):
                    raise SurveyError(f"{self.name} crosses itself")
                continue
            shared = set(first) & set(second)
            others = (set(first) | set(second)) - shared
            if any(on_segment(p, s) for p in others for s in (first, second) if p not in s):
                raise SurveyError(f"{self.name} folds back on itself")

    def classify(self, p: Point) -> str:
        if any(on_segment(p, side) for side in self.sides):
            return "boundary"
        inside = False
        for a, b in self.sides:
            if (a.y > p.y) != (b.y > p.y):
                crossing = a.x + Fraction((p.y - a.y) * (b.x - a.x), b.y - a.y)
                if crossing > p.x:
                    inside = not inside
        return "inside" if inside else "outside"


def convex_hull(points: Iterable[Point]) -> list[Point]:
    ordered = sorted(set(points))

    def half(sequence: Sequence[Point]) -> list[Point]:
        chain_: list[Point] = []
        for p in sequence:
            while len(chain_) >= 2 and cross(chain_[-2], chain_[-1], p) <= 0:
                chain_.pop()
            chain_.append(p)
        return chain_[:-1]

    return half(ordered) + half(ordered[::-1])


def crosses_properly(first: Segment, second: Segment) -> bool:
    a, b = first
    c, d = second
    return sign(cross(a, b, c)) * sign(cross(a, b, d)) < 0 and \
        sign(cross(c, d, a)) * sign(cross(c, d, b)) < 0


def interior_overlap(p: Parcel, q: Parcel) -> bool:
    """True when the two parcels share some area, not just an edge or corner."""
    if any(crosses_properly(s, t) for s in p.sides for t in q.sides):
        return True
    # Work in doubled coordinates so midpoints stay integral, then quadruple
    # to make room for points just beside each midpoint.
    def scaled(parcel: Parcel) -> Parcel:
        return Parcel(parcel.name, tuple(Point(8 * x, 8 * y) for x, y in parcel.corners))

    big_p, big_q = scaled(p), scaled(q)
    for a, b in chain(big_p.sides, big_q.sides):
        mid = Point((a.x + b.x) // 2, (a.y + b.y) // 2)
        dx, dy = (b.x - a.x) // 8, (b.y - a.y) // 8
        step = gcd(dx, dy)
        for side in (1, -1):
            probe = Point(mid.x - side * dy // step, mid.y + side * dx // step)
            if big_p.classify(probe) == "inside" == big_q.classify(probe):
                return True
    return False


class Survey:
    def __init__(self) -> None:
        self.parcels: dict[str, Parcel] = {}
        self.landmarks: dict[str, Point] = {}
        self.commands: dict[str, Callable[..., str]] = {
            "parcel": self.add_parcel,
            "landmark": self.add_landmark,
            "area": self.describe_area,
            "hull": self.describe_hull,
            "locate": self.locate,
            "overlap": self.overlap,
            "nearest": self.nearest,
            "fence": self.fence,
            "report": self.report,
        }

    def get(self, name: str) -> Parcel:
        try:
            return self.parcels[name]
        except KeyError:
            raise SurveyError(f"unknown parcel {name}") from None

    def add_parcel(self, name: str, *corners: str) -> str:
        if name in self.parcels:
            raise SurveyError(f"parcel {name} is already registered")
        parcel = Parcel(name, tuple(map(read_point, corners)))
        parcel.validate()
        self.parcels[name] = parcel
        shape = "convex" if parcel.convex else "concave"
        return f"registered {name}: {len(corners)} corners, {shape}"

    def add_landmark(self, name: str, where: str) -> str:
        self.landmarks[name] = read_point(where)
        return f"landmark {name} at {self.landmarks[name]}"

    def describe_area(self, name: str) -> str:
        p = self.get(name)
        return (
            f"{name}: area {p.area}, perimeter {p.perimeter:.3f}, "
            f"{p.interior_points} interior and {p.boundary_points} boundary lattice points"
        )

    def describe_hull(self, *names: str) -> str:
        if not names:
            raise SurveyError("hull needs at least one parcel")
        hull = Parcel("hull", tuple(convex_hull(
            chain.from_iterable(self.get(n).corners for n in names))))
        used = sum((self.get(n).area for n in set(names)), Fraction(0))
        ring = " ".join(map(str, hull.corners))
        return f"hull of {', '.join(names)}: {ring}; area {hull.area}, spare {hull.area - used}"

    def locate(self, mark: str) -> str:
        if mark not in self.landmarks:
            raise SurveyError(f"unknown landmark {mark}")
        here = self.landmarks[mark]
        found = [
            f"{name} ({verdict})"
            for name, parcel in sorted(self.parcels.items())
            if (verdict := parcel.classify(here)) != "outside"
        ]
        return f"{mark} is in: {', '.join(found) or 'no parcel'}"

    def overlap(self, first: str, second: str) -> str:
        p, q = self.get(first), self.get(second)
        if interior_overlap(p, q):
            verdict = "overlap"
        elif any(segments_touch(s, t) for s in p.sides for t in q.sides):
            verdict = "touch but do not overlap"
        else:
            verdict = "are separate"
        return f"{first} and {second} {verdict}"

    def nearest(self) -> str:
        if len(self.landmarks) < 2:
            raise SurveyError("need two landmarks")
        items = sorted(self.landmarks.items(), key=lambda kv: (kv[1], kv[0]))
        best, pair = inf, None
        for index, (name, p) in enumerate(items):
            for other, q in items[index + 1:]:
                if q.x - p.x > best:
                    break
                if (d := dist(p, q)) < best:
                    best, pair = d, (name, other)
        assert pair
        return f"closest landmarks: {pair[0]} and {pair[1]}, {best:.3f} apart"

    def fence(self, name: str) -> str:
        """Sides identical to a side of an earlier parcel are already fenced."""
        parcel = self.get(name)
        earlier: set[frozenset[Point]] = set()
        for other in self.parcels.values():
            if other.name == name:
                break
            earlier.update(map(frozenset, other.sides))
        needed = [s for s in parcel.sides if frozenset(s) not in earlier]
        length = fsum(dist(*s) for s in needed)
        return f"fence for {name}: {len(needed)} side(s), {length:.3f}"

    def report(self) -> str:
        if not self.parcels:
            return "no parcels"
        ranked = sorted(self.parcels.values(), key=lambda p: (-p.area, p.name))
        rows = [f"  {i}. {p.name:<8}{str(p.area):>7}" for i, p in enumerate(ranked, 1)]
        total = sum((p.area for p in ranked), Fraction(0))
        return "\n".join(["parcels by size:", *rows, f"  total {total}"])


def read_point(text: str) -> Point:
    x, comma, y = text.partition(",")
    try:
        point = Point(int(x), int(y))
    except ValueError:
        raise SurveyError(f"'{text}' is not an x,y pair") from None
    if not comma or max(map(abs, point)) > 10**6:
        raise SurveyError(f"'{text}' is out of range")
    return point


def main() -> None:
    survey = Survey()
    for number, line in enumerate(sys.stdin, 1):
        verb, *args = line.split() or [""]
        if not verb or verb.startswith("#"):
            continue
        try:
            action = survey.commands.get(verb)
            if action is None:
                raise SurveyError(f"unknown request '{verb}'")
            try:
                signature(action).bind(*args)
            except TypeError:
                raise SurveyError(f"wrong number of arguments for {verb}") from None
            print(action(*args))
        except SurveyError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
