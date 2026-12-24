"""Draws transformed shapes on a character canvas.

    canvas WIDTH HEIGHT [step=S]          size in world units; origin at centre
    shape NAME circle radius=R
    shape NAME box width=W height=H
    shape NAME polygon points=X,Y;X,Y;X,Y...
    shape NAME stroke points=X,Y;X,Y... [thick=T]
    place SHAPE [char=C] [as=ID] [scale=S | scale=SX,SY] [turn=DEG] [at=X,Y]
    group NAME = ID ID...                 later transforms move them together
    transform ID|GROUP [scale=] [turn=] [at=]
    probe X,Y                             what is drawn at a point
    bounds ID | drop ID | render | scene

Options of 'place' and 'transform' are applied in the order they are written.
"""

import math
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from inspect import signature


class SceneError(Exception):
    pass


@dataclass(frozen=True)
class Vec:
    x: float
    y: float

    def __sub__(self, other):
        return Vec(self.x - other.x, self.y - other.y)

    def dot(self, other):
        return self.x * other.x + self.y * other.y


@dataclass(frozen=True)
class Affine:
    """The map (x, y) -> (a x + b y + e, c x + d y + f)."""

    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0

    @classmethod
    def scaling(cls, sx, sy):
        return cls(a=sx, d=sy)

    @classmethod
    def rotation(cls, degrees):
        # Exact values for right angles keep edges from flickering.
        quarter = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}
        angle = math.radians(degrees)
        cos, sin = quarter.get(degrees % 360, (math.cos(angle), math.sin(angle)))
        return cls(a=cos, b=-sin, c=sin, d=cos)

    @classmethod
    def translation(cls, x, y):
        return cls(e=x, f=y)

    def apply(self, p):
        return Vec(self.a * p.x + self.b * p.y + self.e, self.c * p.x + self.d * p.y + self.f)

    def then(self, after):
        origin = after.apply(Vec(self.e, self.f))
        return Affine(
            after.a * self.a + after.b * self.c, after.a * self.b + after.b * self.d,
            after.c * self.a + after.d * self.c, after.c * self.b + after.d * self.d,
            origin.x, origin.y,
        )

    @property
    def determinant(self):
        return self.a * self.d - self.b * self.c

    def inverse(self):
        det = self.determinant
        a, b, c, d = self.d / det, -self.b / det, -self.c / det, self.a / det
        return Affine(a, b, c, d, -(a * self.e + b * self.f), -(c * self.e + d * self.f))


class Shape(ABC):
    @abstractmethod
    def contains(self, p: Vec) -> bool:
        """Whether a point in the shape's own coordinates is covered."""

    @abstractmethod
    def bounds(self, matrix: Affine) -> tuple[float, float, float, float]:
        """Left, bottom, right and top of the shape after a transform."""


class Circle(Shape):
    def __init__(self, radius):
        self.radius = radius

    def contains(self, p):
        return p.dot(p) <= self.radius**2 + 1e-9

    def bounds(self, matrix):
        half_width = self.radius * math.hypot(matrix.a, matrix.b)
        half_height = self.radius * math.hypot(matrix.c, matrix.d)
        return (matrix.e - half_width, matrix.f - half_height,
                matrix.e + half_width, matrix.f + half_height)


class Polygon(Shape):
    def __init__(self, points):
        self.points = points

    def contains(self, p):
        inside = False
        for a, b in zip(self.points, self.points[1:] + self.points[:1]):
            if distance_to_segment(p, a, b) < 1e-9:
                return True
            if (a.y > p.y) != (b.y > p.y):
                if p.x < a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y):
                    inside = not inside
        return inside

    def bounds(self, matrix):
        return box_around(map(matrix.apply, self.points))


class Stroke(Shape):
    """A line through several points, with round ends."""

    def __init__(self, points, thickness):
        self.points = points
        self.reach = thickness / 2

    def contains(self, p):
        return any(distance_to_segment(p, a, b) <= self.reach + 1e-9
                   for a, b in zip(self.points, self.points[1:]))

    def bounds(self, matrix):
        pen = Circle(self.reach)
        corners = []
        for point in self.points:
            left, bottom, right, top = pen.bounds(Affine(e=point.x, f=point.y).then(matrix))
            corners += [Vec(left, bottom), Vec(right, top)]
        return box_around(corners)


def distance_to_segment(p, a, b):
    along, offset = b - a, p - a
    length = along.dot(along)
    t = max(0.0, min(1.0, offset.dot(along) / length)) if length else 0.0
    return math.hypot(offset.x - t * along.x, offset.y - t * along.y)


def box_around(points):
    points = list(points)
    xs, ys = [p.x for p in points], [p.y for p in points]
    return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Item:
    name: str
    shape_name: str
    shape: Shape
    char: str
    matrix: Affine

    def covers(self, p):
        return self.shape.contains(self.matrix.inverse().apply(p))


# --- option parsing ----------------------------------------------------------


def number(text):
    try:
        value = float(text)
    except ValueError:
        raise SceneError(f"'{text}' is not a number") from None
    if not abs(value) <= 1e6:
        raise SceneError(f"'{text}' is out of range")
    return value


def positive(text):
    value = number(text)
    if value < 1e-3:
        raise SceneError(f"'{text}' must be positive")
    return value


def vector(text):
    x, comma, y = text.partition(",")
    if not comma:
        raise SceneError(f"'{text}' is not a point (write X,Y)")
    return Vec(number(x), number(y))


def point_list(text, least):
    points = [vector(part) for part in text.split(";")]
    if len(points) < least:
        raise SceneError(f"at least {least} points are needed")
    return points


def options(words, allowed):
    """Turn key=value words into pairs, keeping their order."""
    pairs = []
    for word in words:
        key, equals, value = word.partition("=")
        if not equals or not value:
            raise SceneError(f"expected an option like key=value, got '{word}'")
        if key not in allowed:
            raise SceneError(f"unknown option '{key}'")
        if any(key == other for other, _ in pairs):
            raise SceneError(f"option '{key}' is given twice")
        pairs.append((key, value))
    return pairs


def parse_transform(pairs):
    matrix = Affine()
    for key, value in pairs:
        if key == "scale":
            sx, _, sy = value.partition(",")
            matrix = matrix.then(Affine.scaling(positive(sx), positive(sy or sx)))
        elif key == "turn":
            matrix = matrix.then(Affine.rotation(number(value)))
        elif key == "at":
            offset = vector(value)
            matrix = matrix.then(Affine.translation(offset.x, offset.y))
    return matrix


def build_shape(kind, words):
    needed = {"circle": {"radius"}, "box": {"width", "height"},
              "polygon": {"points"}, "stroke": {"points"}}
    if kind not in needed:
        raise SceneError(f"unknown kind of shape '{kind}'")
    optional = {"thick"} if kind == "stroke" else set()
    given = dict(options(words, needed[kind] | optional))
    if missing := needed[kind] - given.keys():
        raise SceneError(f"{kind} needs {' and '.join(sorted(missing))}")
    if kind == "circle":
        return Circle(positive(given["radius"]))
    if kind == "box":
        x, y = positive(given["width"]) / 2, positive(given["height"]) / 2
        return Polygon([Vec(-x, -y), Vec(x, -y), Vec(x, y), Vec(-x, y)])
    if kind == "polygon":
        return Polygon(point_list(given["points"], 3))
    return Stroke(point_list(given["points"], 2), positive(given.get("thick", "1")))


# --- the scene ---------------------------------------------------------------


class Scene:
    def __init__(self):
        self.width, self.height, self.step = 40.0, 16.0, 1.0
        self.shapes = {}
        self.items = {}
        self.groups = {}
        self.placed = 0

    def item(self, name):
        if name not in self.items:
            raise SceneError(f"nothing in the scene is called '{name}'")
        return self.items[name]

    def topmost(self, p):
        covering = (item for item in reversed(self.items.values()) if item.covers(p))
        return next(covering, None)

    def canvas(self, width, height, *rest):
        width, height = positive(width), positive(height)
        step = positive(dict(options(rest, {"step"})).get("step", "1"))
        if width / step > 120 or height / step > 60:
            raise SceneError("the canvas may have at most 120 by 60 characters")
        self.width, self.height, self.step = width, height, step

    def shape(self, name, kind, *words):
        self.shapes[name] = build_shape(kind, words)

    def place(self, shape_name, *words):
        if shape_name not in self.shapes:
            raise SceneError(f"no shape called '{shape_name}'")
        pairs = options(words, {"char", "as", "scale", "turn", "at"})
        given = dict(pairs)
        name = given.get("as", f"{shape_name}{self.placed + 1}")
        char = given.get("char", "#")
        if len(char) != 1:
            raise SceneError("char must be a single character")
        if name in self.items or name in self.groups:
            raise SceneError(f"the name '{name}' is taken")
        matrix = parse_transform(pairs)
        self.items[name] = Item(name, shape_name, self.shapes[shape_name], char, matrix)
        self.placed += 1

    def group(self, name, equals, *members):
        if equals != "=" or not members:
            raise SceneError("usage: group NAME = ID ID...")
        if name in self.items:
            raise SceneError(f"the name '{name}' is taken")
        self.groups[name] = [self.item(member).name for member in dict.fromkeys(members)]

    def transform(self, name, *words):
        change = parse_transform(options(words, {"scale", "turn", "at"}))
        items = [self.item(member) for member in self.groups.get(name, [name])]
        matrices = [item.matrix.then(change) for item in items]
        if any(matrix.determinant < 1e-12 for matrix in matrices):
            raise SceneError("that would shrink the shape to nothing")
        for item, matrix in zip(items, matrices):
            item.matrix = matrix

    def drop(self, name):
        del self.items[self.item(name).name]
        for members in self.groups.values():
            if name in members:
                members.remove(name)

    def probe(self, point):
        item = self.topmost(vector(point))
        print(f"at {point}: " + (f"{item.name} ({item.char})" if item else "nothing"))

    def bounds(self, name):
        item = self.item(name)
        left, bottom, right, top = (round(v, 2) + 0.0 for v in item.shape.bounds(item.matrix))
        print(f"{name}: x {left:g} to {right:g}, y {bottom:g} to {top:g}")

    def render(self):
        columns, rows = round(self.width / self.step), round(self.height / self.step)
        print("+" + "-" * columns + "+")
        for row in range(rows):
            y = self.height / 2 - (row + 0.5) * self.step
            cells = (self.topmost(Vec((column + 0.5) * self.step - self.width / 2, y))
                     for column in range(columns))
            print("|" + "".join(item.char if item else " " for item in cells) + "|")
        print("+" + "-" * columns + "+")

    def scene(self):
        print(f"{len(self.items)} items, back to front")
        for item in self.items.values():
            print(f"  {item.name} ({item.shape_name}, '{item.char}')")
        for name, members in self.groups.items():
            print(f"  group {name}: {' '.join(members) or 'empty'}")


COMMANDS = ("canvas", "shape", "place", "group", "transform", "drop",
            "probe", "bounds", "render", "scene")


def main():
    scene = Scene()
    for line_number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("//"):
            continue
        command, *arguments = words
        try:
            if command not in COMMANDS:
                raise SceneError(f"unknown command '{command}'")
            method = getattr(scene, command)
            try:
                signature(method).bind(*arguments)
            except TypeError:
                raise SceneError(f"wrong number of arguments for '{command}'") from None
            method(*arguments)
        except SceneError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
