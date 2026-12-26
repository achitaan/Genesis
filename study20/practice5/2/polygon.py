"""Exact plane geometry on named polygons.

Coordinates are integers, decimals or fractions such as 7/2, and every result
is computed with rational arithmetic, so nothing is ever 'almost' on an edge.
"""

import sys
from decimal import Decimal
from fractions import Fraction
from typing import NamedTuple

HELP = """\
poly NAME X,Y X,Y X,Y ...    hull NAME of X,Y ...
area NAME                    centroid NAME
convex NAME                  locate X,Y in NAME
shift NAME by X,Y            turn NAME [times]      (quarter turns)
clip NAME by NAME as NAME    overlap NAME NAME
list                         help"""


class Point(NamedTuple):
    x: Fraction
    y: Fraction

    def __str__(self):
        return f"({self.x}, {self.y})"


type Polygon = tuple[Point, ...]


class GeometryError(Exception):
    pass


# --- geometry ----------------------------------------------------------------


def cross(o: Point, a: Point, b: Point) -> Fraction:
    """Positive when o -> a -> b turns left."""
    return (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)


def edges(polygon: Polygon):
    return zip(polygon, polygon[1:] + polygon[:1])


def signed_area(polygon: Polygon) -> Fraction:
    return sum((a.x * b.y - b.x * a.y for a, b in edges(polygon)), Fraction(0)) / 2


def counter_clockwise(polygon: Polygon) -> Polygon:
    return polygon if signed_area(polygon) > 0 else polygon[::-1]


def centroid(polygon: Polygon) -> Point:
    total_x = total_y = Fraction(0)
    for a, b in edges(polygon):
        weight = a.x * b.y - b.x * a.y
        total_x += (a.x + b.x) * weight
        total_y += (a.y + b.y) * weight
    scale = 6 * signed_area(polygon)
    return Point(total_x / scale, total_y / scale)


def on_segment(p: Point, a: Point, b: Point) -> bool:
    return (
        cross(a, b, p) == 0
        and min(a.x, b.x) <= p.x <= max(a.x, b.x)
        and min(a.y, b.y) <= p.y <= max(a.y, b.y)
    )


def segments_meet(a: Point, b: Point, c: Point, d: Point) -> bool:
    """True when the closed segments ab and cd share at least one point."""
    if cross(a, b, c) * cross(a, b, d) < 0 and cross(c, d, a) * cross(c, d, b) < 0:
        return True
    return (
        on_segment(c, a, b) or on_segment(d, a, b)
        or on_segment(a, c, d) or on_segment(b, c, d)
    )


def is_simple(polygon: Polygon) -> bool:
    sides = list(edges(polygon))
    last = len(sides) - 1
    for i, (a, b) in enumerate(sides):
        _, following = sides[(i + 1) % len(sides)]
        if on_segment(following, a, b) or on_segment(a, b, following):
            return False  # the outline doubles back on itself
        for j in range(i + 2, len(sides)):
            if (i, j) != (0, last) and segments_meet(a, b, *sides[j]):
                return False
    return True


def is_convex(polygon: Polygon) -> bool:
    ring = counter_clockwise(polygon)
    following = ring[1:] + ring[:1]
    after = ring[2:] + ring[:2]
    return all(cross(a, b, c) >= 0 for a, b, c in zip(ring, following, after))


def locate(p: Point, polygon: Polygon) -> str:
    if any(on_segment(p, a, b) for a, b in edges(polygon)):
        return "on the boundary of"
    inside = False
    for a, b in edges(polygon):
        if (a.y > p.y) != (b.y > p.y):
            crossing = a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y)
            if crossing > p.x:
                inside = not inside
    return "inside" if inside else "outside"


def convex_hull(points: list[Point]) -> Polygon:
    """Andrew's monotone chain, dropping points in the middle of an edge."""

    def half(ordered):
        chain = []
        for p in ordered:
            while len(chain) >= 2 and cross(chain[-2], chain[-1], p) <= 0:
                chain.pop()
            chain.append(p)
        return chain[:-1]

    ordered = sorted(set(points))
    return tuple(half(ordered) + half(reversed(ordered)))


def clip(subject: Polygon, window: Polygon) -> Polygon:
    """Sutherland-Hodgman clipping of a polygon against a convex window."""
    result = list(subject)
    for a, b in edges(counter_clockwise(window)):
        previous_ring, result = result, []
        for i, current in enumerate(previous_ring):
            previous = previous_ring[i - 1]
            side, previous_side = cross(a, b, current), cross(a, b, previous)
            if side * previous_side < 0:
                t = previous_side / (previous_side - side)
                result.append(Point(previous.x + t * (current.x - previous.x),
                                    previous.y + t * (current.y - previous.y)))
            if side >= 0:
                result.append(current)
    return tuple(p for i, p in enumerate(result) if p != result[i - 1])


def overlaps(first: Polygon, second: Polygon) -> bool:
    if any(segments_meet(*s, *t) for s in edges(first) for t in edges(second)):
        return True
    return locate(first[0], second) == "inside" or locate(second[0], first) == "inside"


# --- input -------------------------------------------------------------------


def parse_point(text: str) -> Point:
    parts = text.split(",")
    if len(parts) != 2:
        raise GeometryError(f"'{text}' is not a point (write X,Y)")
    try:
        return Point(*(Fraction(part) for part in parts))
    except (ValueError, ZeroDivisionError):
        raise GeometryError(f"'{text}' has a bad coordinate") from None


def parse_polygon(words: list[str]) -> Polygon:
    polygon = tuple(parse_point(word) for word in words)
    if len(polygon) < 3:
        raise GeometryError("a polygon needs at least 3 points")
    if len(set(polygon)) != len(polygon):
        raise GeometryError("the same corner appears twice")
    if signed_area(polygon) == 0 or not is_simple(polygon):
        raise GeometryError("the outline touches or crosses itself")
    return counter_clockwise(polygon)


def outline(polygon: Polygon) -> str:
    return " ".join(map(str, polygon))


def decimal(value: Fraction) -> str:
    """Show a fraction, with a rounded decimal when it is not whole."""
    if value.denominator == 1:
        return str(value)
    approximate = Decimal(value.numerator) / Decimal(value.denominator)
    return f"{value} (about {approximate:.4f})"


def execute(shapes: dict[str, Polygon], line: str) -> str:
    def shape(name: str) -> Polygon:
        if name not in shapes:
            raise GeometryError(f"no polygon named '{name}'")
        return shapes[name]

    match line.split():
        case ["poly", name, *points]:
            shapes[name] = parse_polygon(points)
            return f"{name}: {len(points)} corners"
        case ["hull", name, "of", *points]:
            hull = convex_hull([parse_point(p) for p in points])
            if len(hull) < 3:
                raise GeometryError("the points all lie on one line")
            shapes[name] = hull
            return f"{name}: {outline(hull)}"
        case ["area", name]:
            return f"area of {name} is {decimal(signed_area(shape(name)))}"
        case ["centroid", name]:
            return f"centroid of {name} is {centroid(shape(name))}"
        case ["convex", name]:
            return f"{name} is {'convex' if is_convex(shape(name)) else 'not convex'}"
        case ["locate", point, "in", name]:
            where = locate(parse_point(point), shape(name))
            return f"{parse_point(point)} is {where} {name}"
        case ["shift", name, "by", offset]:
            dx, dy = parse_point(offset)
            shapes[name] = tuple(Point(p.x + dx, p.y + dy) for p in shape(name))
            return f"{name}: {outline(shapes[name])}"
        case ["turn", name, *times] if len(times) < 2:
            count = times[0] if times else "1"
            if not count.lstrip("-").isdecimal():
                raise GeometryError(f"'{count}' is not a number of quarter turns")
            polygon = shape(name)
            for _ in range(int(count) % 4):
                polygon = tuple(Point(-p.y, p.x) for p in polygon)
            shapes[name] = polygon
            return f"{name}: {outline(polygon)}"
        case ["clip", name, "by", window, "as", result]:
            if not is_convex(shape(window)):
                raise GeometryError(f"{window} must be convex to clip with")
            piece = clip(shape(name), shape(window))
            if len(piece) < 3 or signed_area(piece) == 0:
                return f"{name} and {window} have no area in common"
            shapes[result] = piece
            return f"{result}: {outline(piece)}"
        case ["overlap", first, second]:
            touching = overlaps(shape(first), shape(second))
            return f"{first} and {second} {'share points' if touching else 'are apart'}"
        case ["list"]:
            rows = (f"{name}: {outline(p)}" for name, p in sorted(shapes.items()))
            return "\n".join(rows) or "no polygons"
        case ["help"]:
            return HELP
        case [verb, *_] if any(f"{verb} " in row for row in HELP.splitlines()):
            raise GeometryError(f"could not understand '{verb}' (see help)")
        case [verb, *_]:
            raise GeometryError(f"unknown command '{verb}'")


def main() -> None:
    shapes: dict[str, Polygon] = {}
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip() or line.startswith("#"):
            continue
        try:
            print(execute(shapes, line))
        except GeometryError as problem:
            print(f"{number}: error: {problem}")


if __name__ == "__main__":
    main()
