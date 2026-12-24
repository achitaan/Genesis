"""Exact plane geometry with polygons.

  poly NAME x,y x,y ...      a simple polygon, in either direction
  hull NAME x,y x,y ...      the convex hull of some points
  info NAME                  area, perimeter, centroid, shape
  where NAME x,y ...         inside, outside or on the edge
  clip NEW = A by B          the part of A inside the convex polygon B
  split A x,y x,y            cut a polygon by a line, give both areas
  triangles NAME             triangulate by cutting off ears
  distance A B               shortest distance between two polygons
  move NEW = A [by x,y] [turn QUARTERS] [scale K]

Coordinates are integers, decimals or fractions such as 7/3 and stay exact.
"""

import sys
from fractions import Fraction as F
from itertools import islice
from math import gcd, isqrt, sqrt


def pairs(items):
    """Neighbouring pairs round a ring: ab bc cd da."""
    return zip(items, items[1:] + items[:1])


def turn(a, b, c):
    """Positive when a, b, c turn left, zero when they are in line."""
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def between(a, b, p):
    """Is p, known to be in line with a and b, on the segment ab?"""
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def segments_touch(a, b, c, d):
    t1, t2 = turn(a, b, c), turn(a, b, d)
    t3, t4 = turn(c, d, a), turn(c, d, b)
    if (t1 > 0) != (t2 > 0) and (t3 > 0) != (t4 > 0) and t1 and t2 and t3 and t4:
        return True
    return any(t == 0 and between(p, q, r) for t, p, q, r in
               ((t1, a, b, c), (t2, a, b, d), (t3, c, d, a), (t4, c, d, b)))


def square_distance(p, a, b):
    """Squared distance from the point p to the segment ab."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    along = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)
    along = max(F(0), min(F(1), along))
    ex, ey = a[0] + along * dx - p[0], a[1] + along * dy - p[1]
    return ex * ex + ey * ey


def crossing(a, b, p, q):
    """Where the segment ab meets the endless line pq."""
    da, db = turn(p, q, a), turn(p, q, b)
    k = da / (da - db)
    return a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])


def exact_root(value):
    """The square root as a Fraction, or None when it is irrational."""
    top, bottom = isqrt(value.numerator), isqrt(value.denominator)
    if top * top == value.numerator and bottom * bottom == value.denominator:
        return F(top, bottom)
    return None


def root_text(value):
    root = exact_root(value)
    return num(root) if root is not None else f"about {sqrt(value):.4f}"


def num(value):
    """Decimals if they are short, otherwise a fraction."""
    if value.denominator == 1:
        return str(value.numerator)
    for digits in (1, 2, 3):
        if 10 ** digits % value.denominator == 0:
            return f"{float(value):.{digits}f}"
    return f"{value.numerator}/{value.denominator}"


def spot(p):
    return f"({num(p[0])}, {num(p[1])})"


def tidy(points):
    """Drop repeated points and corners in the middle of a straight edge."""
    points = [p for p, q in pairs(points) if p != q]
    changed = True
    while changed and len(points) > 2:
        changed = False
        for i, p in enumerate(points):
            if turn(points[i - 1], p, points[(i + 1) % len(points)]) == 0:
                del points[i]
                changed = True
                break
    return points


class Polygon:
    """Corners in counter-clockwise order, with no straight corners."""

    def __init__(self, points):
        points = tidy(list(points))
        if len(points) < 3:
            raise ValueError("a polygon needs three corners that are not in line")
        double = sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs(points))
        if double < 0:
            points.reverse()
        # Start from the lowest corner, so equal polygons look the same.
        first = min(range(len(points)), key=lambda i: (points[i][1], points[i][0]))
        self.points = points[first:] + points[:first]
        self.area = abs(double) / 2

    @classmethod
    def simple(cls, points):
        polygon = cls(points)
        edges = list(pairs(polygon.points))
        n = len(edges)
        for i in range(n):
            for j in range(i + 2, n):
                if (i, j) != (0, n - 1) and segments_touch(*edges[i], *edges[j]):
                    raise ValueError(f"the outline crosses itself near "
                                     f"{spot(edges[i][0])} and {spot(edges[j][0])}")
        return polygon

    @classmethod
    def hull(cls, points):
        ordered = sorted(set(points))

        def half(sequence):
            chain = []
            for p in sequence:
                while len(chain) > 1 and turn(chain[-2], chain[-1], p) <= 0:
                    chain.pop()
                chain.append(p)
            return chain[:-1]

        return cls(half(ordered) + half(reversed(ordered)))

    def __len__(self):
        return len(self.points)

    def __iter__(self):
        return iter(self.points)

    def __contains__(self, p):
        return self.locate(p) != "outside"

    def corners(self):
        """Yield (previous, corner, next)."""
        for i, p in enumerate(self.points):
            yield self.points[i - 1], p, self.points[(i + 1) % len(self)]

    @property
    def convex(self):
        return all(turn(*corner) > 0 for corner in self.corners())

    def perimeter(self):
        rational, rest = F(0), 0.0
        for a, b in pairs(self.points):
            square = (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
            root = exact_root(square)
            if root is None:
                rest += sqrt(square)
            else:
                rational += root
        return num(rational) if not rest else f"about {float(rational) + rest:.4f}"

    def centroid(self):
        x = y = F(0)
        for a, b in pairs(self.points):
            weight = a[0] * b[1] - b[0] * a[1]
            x += (a[0] + b[0]) * weight
            y += (a[1] + b[1]) * weight
        return x / (6 * self.area), y / (6 * self.area)

    def locate(self, p):
        inside = False
        for a, b in pairs(self.points):
            side = turn(a, b, p)
            if side == 0 and between(a, b, p):
                return "on the edge"
            if (a[1] > p[1]) != (b[1] > p[1]) and (side > 0) == (b[1] > a[1]):
                inside = not inside
        return "inside" if inside else "outside"

    def cut(self, p, q):
        """Corners of the part to the left of the line pq (Sutherland-Hodgman)."""
        kept = []
        for a, b in pairs(self.points):
            da, db = turn(p, q, a), turn(p, q, b)
            if da >= 0:
                kept.append(a)
            if da * db < 0:
                kept.append(crossing(a, b, p, q))
        return kept

    def clipped(self, window):
        if not window.convex:
            raise ValueError("the clipping polygon must be convex")
        result = self
        for p, q in pairs(window.points):
            corners = tidy(result.cut(p, q))
            if len(corners) < 3:
                return None
            result = Polygon(corners)
        return result

    def ears(self):
        """Yield the triangles left when ears are cut off one at a time."""
        ring = list(self.points)
        while len(ring) > 3:
            for i, tip in enumerate(ring):
                before, after = ring[i - 1], ring[(i + 1) % len(ring)]
                if turn(before, tip, after) <= 0:
                    continue
                if any(p not in (before, tip, after)
                       and turn(before, tip, p) >= 0
                       and turn(tip, after, p) >= 0
                       and turn(after, before, p) >= 0 for p in ring):
                    continue
                yield before, tip, after
                del ring[i]
                break
            else:
                raise ValueError("no ear found")
        yield tuple(ring)

    def square_distance(self, other):
        if any(p in other for p in self) or any(p in self for p in other):
            return F(0)
        mine, theirs = list(pairs(self.points)), list(pairs(other.points))
        if any(segments_touch(*s, *t) for s in mine for t in theirs):
            return F(0)
        return min(min(square_distance(p, *t) for p in self for t in theirs),
                   min(square_distance(p, *s) for p in other for s in mine))

    def moved(self, function):
        return Polygon(map(function, self.points))

    def __str__(self):
        return " ".join(map(spot, self.points))


# ------------------------------------------------------------------ commands

def read_point(text):
    x, comma, y = text.partition(",")
    if not comma:
        raise ValueError(f"expected x,y but found {text!r}")
    try:
        return F(x), F(y)
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"bad coordinates {text!r}") from None


def cmd_poly(shapes, name, *points):
    shapes[name] = Polygon.simple(map(read_point, points))
    print(f"{name}: {len(shapes[name])} corners, area {num(shapes[name].area)}")


def cmd_hull(shapes, name, *points):
    shapes[name] = Polygon.hull(map(read_point, points))
    print(f"{name}: hull {shapes[name]}")


def cmd_info(shapes, name):
    shape = shapes[name]
    if shape.convex:
        kind = "convex"
    else:
        dents = [spot(p) for a, p, b in shape.corners() if turn(a, p, b) < 0]
        kind = "dented at " + " ".join(dents)
    names = {3: "triangle", 4: "quadrilateral", 5: "pentagon", 6: "hexagon"}
    print(f"{name}: {names.get(len(shape), f'{len(shape)}-gon')}, {kind}")
    print(f"  area {num(shape.area)}, perimeter {shape.perimeter()},"
          f" centroid {spot(shape.centroid())}")
    if all(c.denominator == 1 for p in shape for c in p):
        print("  lattice points: {} inside, {} on the edge".format(*lattice(shape)))


def lattice(shape):
    """Pick's theorem: area = inside + edge / 2 - 1."""
    edge = sum(gcd(int(a[0] - b[0]), int(a[1] - b[1])) for a, b in pairs(shape.points))
    return int(shape.area - F(edge, 2) + 1), edge


def cmd_where(shapes, name, *points):
    for p in map(read_point, points):
        print(f"{spot(p)} is {shapes[name].locate(p)} of {name}")


def cmd_clip(shapes, new, equals, a, by, b):
    result = shapes[a].clipped(shapes[b])
    if result is None:
        print(f"{new}: {a} and {b} do not overlap")
    else:
        shapes[new] = result
        share = 100 * result.area / shapes[a].area
        print(f"{new}: {result}, area {num(result.area)}, {float(share):.1f}% of {a}")


def cmd_split(shapes, name, p, q):
    p, q = read_point(p), read_point(q)
    if p == q:
        raise ValueError("a line needs two different points")
    left, right = shapes[name].cut(p, q), shapes[name].cut(q, p)
    areas = [sum((a[0] * b[1] - b[0] * a[1] for a, b in pairs(side)), F(0)) / 2
             for side in (left, right)]
    print(f"{name}: left {num(areas[0])}, right {num(areas[1])}")


def cmd_triangles(shapes, name):
    total = F(0)
    print(f"{name}: triangles")
    for a, b, c in shapes[name].ears():
        area = turn(a, b, c) / 2
        total += area
        print(f"  {spot(a)} {spot(b)} {spot(c)}  {num(area)}")
    print("  total", num(total), "ok" if total == shapes[name].area else "WRONG")


def cmd_distance(shapes, a, b):
    square = shapes[a].square_distance(shapes[b])
    print(f"{a} to {b}:", root_text(square) if square else "they touch or overlap")


def cmd_move(shapes, new, equals, old, *steps):
    if len(steps) % 2:
        raise ValueError("each step of a move needs a value")
    shape = shapes[old]
    for step, value in zip(islice(steps, 0, None, 2), islice(steps, 1, None, 2)):
        if step == "by":
            dx, dy = read_point(value)
            shape = shape.moved(lambda p: (p[0] + dx, p[1] + dy))
        elif step == "turn":
            for _ in range(int(value) % 4):
                shape = shape.moved(lambda p: (-p[1], p[0]))
        elif step == "scale":
            factor = F(value)
            shape = shape.moved(lambda p: (p[0] * factor, p[1] * factor))
        else:
            raise ValueError(f"unknown step {step}")
    shapes[new] = shape
    print(f"{new}: {shape}")


def main():
    commands = {name[4:]: value for name, value in globals().items()
                if name.startswith("cmd_")}
    shapes = {}
    for line_number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            commands[words[0]](shapes, *words[1:])
        except KeyError as error:
            print(f"line {line_number}: unknown name {error.args[0]}")
        except TypeError:
            print(f"line {line_number}: wrong number of values for {words[0]}")
        except ValueError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
