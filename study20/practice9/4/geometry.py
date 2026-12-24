"""A tiny computational-geometry shell working on named shapes.

Coordinates may be integers, decimals or fractions such as 7/3; all
predicates are evaluated exactly with Fraction.
"""
import math
import re
import sys
from fractions import Fraction

SHAPES = {}
COMMANDS = {}


class GeoError(ValueError):
    pass


def command(name, usage, minimum, maximum=None):
    """Register a handler together with its accepted argument count."""
    def register(func):
        COMMANDS[name] = (func, usage, minimum, maximum if maximum is not None else minimum)
        return func
    return register


def number(token):
    if not re.fullmatch(r"-?\d+(\.\d+|/\d+)?", token):
        raise GeoError(f"not a number: {token}")
    try:
        return Fraction(token)
    except ZeroDivisionError:
        raise GeoError(f"division by zero in {token}") from None


def point(token):
    parts = token.split(",")
    if len(parts) != 2:
        raise GeoError(f"expected x,y but got {token}")
    return number(parts[0]), number(parts[1])


def show(value):
    """Exact rendering: integers plain, short fractions as p/q, else decimal."""
    value = Fraction(value)
    if value.denominator == 1:
        return str(value.numerator)
    if value.denominator <= 1000:
        return f"{value.numerator}/{value.denominator}"
    return f"{float(value):.4f}"


def show_pt(p):
    return f"({show(p[0])}, {show(p[1])})"


def cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def sq_dist(a, b):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


def edges(poly):
    return list(zip(poly, poly[1:] + poly[:1]))


def signed_area(poly):
    return sum((a[0] * b[1] - b[0] * a[1] for a, b in edges(poly)), Fraction(0)) / 2


def perimeter(poly):
    return math.fsum(math.sqrt(sq_dist(a, b)) for a, b in edges(poly))


def on_segment(p, a, b):
    return (cross(a, b, p) == 0
            and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def segments_meet(a, b, c, d):
    d1, d2 = cross(c, d, a), cross(c, d, b)
    d3, d4 = cross(a, b, c), cross(a, b, d)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return True
    return (on_segment(a, c, d) or on_segment(b, c, d)
            or on_segment(c, a, b) or on_segment(d, a, b))


def is_simple(poly):
    sides = edges(poly)
    n = len(sides)
    for i in range(n):
        a, b = sides[i]
        following = sides[(i + 1) % n][1]
        # adjacent edges may only share their common vertex
        if on_segment(following, a, b) or on_segment(a, b, following):
            return False
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if segments_meet(a, b, *sides[j]):
                return False
    return True


def is_convex(poly):
    n = len(poly)
    turns = {cross(poly[i], poly[(i + 1) % n], poly[(i + 2) % n]) > 0
             for i in range(n)
             if cross(poly[i], poly[(i + 1) % n], poly[(i + 2) % n]) != 0}
    return len(turns) == 1 and is_simple(poly)


def locate(p, poly):
    """Return 'inside', 'outside' or 'boundary' using the winding number."""
    winding = 0
    for a, b in edges(poly):
        if on_segment(p, a, b):
            return "boundary"
        if a[1] <= p[1] < b[1] and cross(a, b, p) > 0:
            winding += 1
        elif b[1] <= p[1] < a[1] and cross(a, b, p) < 0:
            winding -= 1
    return "inside" if winding else "outside"


def convex_hull(points):
    pts = sorted(set(points))
    if len(pts) < 3:
        return pts

    def chain(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and cross(out[-2], out[-1], p) <= 0:
                out.pop()
            out.append(p)
        return out[:-1]

    return chain(pts) + chain(reversed(pts))


def centroid(poly):
    area = signed_area(poly)
    if area == 0:
        raise GeoError("centroid undefined for zero area")
    cx = sum((a[0] + b[0]) * cross((0, 0), a, b) for a, b in edges(poly))
    cy = sum((a[1] + b[1]) * cross((0, 0), a, b) for a, b in edges(poly))
    return cx / (6 * area), cy / (6 * area)


def clip(subject, window):
    """Sutherland-Hodgman clipping of subject against a convex window."""
    if signed_area(window) < 0:
        window = window[::-1]
    output = subject
    for a, b in edges(window):
        source, output = output, []
        if not source:
            break
        for p, q in edges(source):
            sp, sq = cross(a, b, p), cross(a, b, q)
            if sp >= 0:
                output.append(p)
            if sp * sq < 0:
                t = sp / (sp - sq)
                output.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return [p for i, p in enumerate(output) if p != output[i - 1]]


def closest_pair(points):
    pts = sorted(points)

    def solve(chunk):
        if len(chunk) <= 3:
            return min((sq_dist(a, b), a, b)
                       for i, a in enumerate(chunk) for b in chunk[i + 1:])
        mid = len(chunk) // 2
        split = chunk[mid][0]
        best = min(solve(chunk[:mid]), solve(chunk[mid:]))
        strip = sorted((p for p in chunk if (p[0] - split) ** 2 <= best[0]),
                       key=lambda p: p[1])
        for i, a in enumerate(strip):
            for b in strip[i + 1:i + 8]:
                best = min(best, (sq_dist(a, b), min(a, b), max(a, b)))
        return best

    return solve(pts)


def shape(name):
    if name not in SHAPES:
        raise GeoError(f"unknown shape {name}")
    return SHAPES[name]


def polygon(name):
    pts = shape(name)
    if len(pts) < 3:
        raise GeoError(f"{name} is not a polygon")
    return pts


@command("shape", "shape NAME x,y ...", 2, 10_000)
def define(name, *tokens):
    pts = [point(t) for t in tokens]
    pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    SHAPES[name] = pts
    kind = {1: "point", 2: "segment"}.get(len(pts), f"{len(pts)}-gon")
    print(f"{name}: {kind}")


@command("area", "area NAME", 1)
def report_area(name):
    pts = polygon(name)
    if not is_simple(pts):
        raise GeoError(f"{name} crosses itself")
    area = signed_area(pts)
    turn = "ccw" if area > 0 else "cw"
    print(f"area {name} = {show(abs(area))} ({turn}), perimeter {perimeter(pts):.4f}")


@command("classify", "classify NAME", 1)
def classify(name):
    pts = polygon(name)
    if all(cross(pts[0], pts[1], p) == 0 for p in pts):
        verdict = "degenerate"
    elif not is_simple(pts):
        verdict = "self-intersecting"
    else:
        verdict = "convex" if is_convex(pts) else "concave"
        lengths = {sq_dist(a, b) for a, b in edges(pts)}
        if len(lengths) == 1:
            verdict += ", equilateral"
    print(f"{name} is {verdict}")


@command("contains", "contains NAME x,y ...", 2, 100)
def contains(name, *tokens):
    pts = polygon(name)
    for token in tokens:
        p = point(token)
        print(f"  {show_pt(p)} is {locate(p, pts)} {name}")


@command("hull", "hull NEW NAME ...", 2, 20)
def hull(target, *names):
    cloud = [p for n in names for p in shape(n)]
    result = convex_hull(cloud)
    SHAPES[target] = result
    print(f"hull {target} ({len(result)} of {len(cloud)}): " + " ".join(map(show_pt, result)))


@command("centroid", "centroid NAME", 1)
def report_centroid(name):
    c = centroid(polygon(name))
    print(f"centroid {name} = {show_pt(c)}, {locate(c, shape(name))}")


@command("clip", "clip NEW SUBJECT WINDOW", 3)
def clip_command(target, subject, window):
    frame = polygon(window)
    if not is_convex(frame):
        raise GeoError(f"window {window} must be convex")
    result = clip(polygon(subject), frame)
    if len(result) < 3 or signed_area(result) == 0:
        print(f"clip {target}: empty")
        return
    SHAPES[target] = result
    print(f"clip {target}: area {show(abs(signed_area(result)))} "
          f"with {len(result)} vertices")


@command("closest", "closest NAME ...", 1, 20)
def closest(*names):
    cloud = [p for n in names for p in shape(n)]
    if len(cloud) < 2:
        raise GeoError("need at least two points")
    d2, a, b = closest_pair(cloud)
    print(f"closest: {show_pt(a)} {show_pt(b)} distance {math.sqrt(d2):.4f}")


@command("intersect", "intersect A B", 2)
def intersect(first, second):
    a, b = shape(first), shape(second)
    if len(a) != 2 or len(b) != 2:
        raise GeoError("intersect needs two segments")
    (p, q), (r, s) = a, b
    if not segments_meet(p, q, r, s):
        print(f"{first} and {second} are disjoint")
        return
    dx1, dy1 = q[0] - p[0], q[1] - p[1]
    dx2, dy2 = s[0] - r[0], s[1] - r[1]
    denom = dx1 * dy2 - dy1 * dx2
    if denom == 0:
        shared = sorted({x for x in (p, q) if on_segment(x, r, s)}
                        | {x for x in (r, s) if on_segment(x, p, q)})
        print(f"{first} and {second} overlap: " + " to ".join(map(show_pt, shared)))
        return
    t = ((r[0] - p[0]) * dy2 - (r[1] - p[1]) * dx2) / denom
    print(f"{first} meets {second} at {show_pt((p[0] + t * dx1, p[1] + t * dy1))}")


@command("lattice", "lattice NAME", 1)
def lattice(name):
    """Pick's theorem: A = I + B/2 - 1."""
    pts = polygon(name)
    if any(c.denominator != 1 for p in pts for c in p):
        raise GeoError("lattice needs integer vertices")
    if not is_simple(pts):
        raise GeoError(f"{name} crosses itself")
    boundary = sum(math.gcd(int(b[0] - a[0]), int(b[1] - a[1])) for a, b in edges(pts))
    interior = abs(signed_area(pts)) - Fraction(boundary, 2) + 1
    print(f"lattice {name}: {boundary} on boundary, {show(interior)} inside")


@command("move", "move NAME dx,dy [scale]", 2, 3)
def move(name, offset, scale="1"):
    dx, dy = point(offset)
    k = number(scale)
    if k == 0:
        raise GeoError("scale must be non-zero")
    SHAPES[name] = [(x * k + dx, y * k + dy) for x, y in shape(name)]
    print(f"moved {name}: " + " ".join(map(show_pt, SHAPES[name])))


def main():
    failures = 0
    for lineno, raw in enumerate(sys.stdin, 1):
        words = raw.split("#", 1)[0].split()
        if not words:
            continue
        verb, args = words[0].lower(), words[1:]
        try:
            if verb not in COMMANDS:
                raise GeoError(f"unknown command {verb}")
            func, usage, low, high = COMMANDS[verb]
            if not low <= len(args) <= high:
                raise GeoError(f"usage: {usage}")
            func(*args)
        except GeoError as err:
            failures += 1
            print(f"line {lineno}: {err}")
    print(f"-- {len(SHAPES)} shapes, {failures} rejected lines")


main()
