#!/usr/bin/env python3
"""blazon: read descriptions of coats of arms, draw and compare them.

All geometry is exact: a point is (X/D, Y/D) with integers X, Y and D.
"""
import re
import sys
from fractions import Fraction

TINCTURES = ("or", "argent", "gules", "azure", "sable", "vert", "purpure",
             "ermine")
LETTERS = dict(zip(TINCTURES, "OAGBSVPE"))
METALS = {"or", "argent"}
COLOURS = {"gules", "azure", "sable", "vert", "purpure"}
COUNTER = "counterchanged"
STRIPES = ("paly", "barry", "bendy", "chequy")
SHAPES = ("roundel", "annulet", "lozenge", "mascle", "billet", "crosslet")
WHERE = ("chief", "fess", "base", "pale")
CHARGEABLE = {"chief", "base", "pale", "fess", "bend", "bend sinister"}
TWO_SIDED = {"fess", "chevron", "pale"}
MAX_PARTS = 16
PICTURE = 60
TOKEN = re.compile(r"(?P<name>[A-Z][A-Za-z]*)|(?P<word>[a-z]+)"
                   r"|(?P<number>[0-9]+)|(?P<sign>[(),=])")


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""


# --------------------------------------------------------------- geometry

FIELD_TESTS = {
    "pale": lambda x, y, d, n: 2 * x < d,
    "fess": lambda x, y, d, n: 2 * y < d,
    "bend": lambda x, y, d, n: y < x,
    "bend sinister": lambda x, y, d, n: x + y < d,
    "chevron": lambda x, y, d, n: 2 * y - d < abs(2 * x - d),
    "saltire": lambda x, y, d, n: abs(2 * y - d) > abs(2 * x - d),
    "quarterly": lambda x, y, d, n: (2 * x < d) == (2 * y < d),
    "paly": lambda x, y, d, n: n * x // d % 2 == 0,
    "barry": lambda x, y, d, n: n * y // d % 2 == 0,
    "bendy": lambda x, y, d, n: n * (y + d - x) // (2 * d) % 2 == 0,
    "chequy": lambda x, y, d, n: (n * x // d + n * y // d) % 2 == 0,
}

ORDINARIES = {
    "chief": lambda x, y, d: 3 * y < d,
    "base": lambda x, y, d: 3 * y >= 2 * d,
    "pale": lambda x, y, d: d <= 3 * x < 2 * d,
    "fess": lambda x, y, d: d <= 3 * y < 2 * d,
    "bend": lambda x, y, d: 5 * abs(x - y) < d,
    "bend sinister": lambda x, y, d: 5 * abs(x + y - d) < d,
    "cross": lambda x, y, d: (4 * abs(2 * x - d) < d
                              or 4 * abs(2 * y - d) < d),
    "saltire": lambda x, y, d: (8 * abs(x - y) < d
                                or 8 * abs(x + y - d) < d),
    "chevron": lambda x, y, d: 0 <= 4 * y - d - 2 * abs(2 * x - d) < d,
    "bordure": lambda x, y, d: 10 * min(x, y, d - x, d - y) < d,
    "canton": lambda x, y, d: 3 * x < d and 3 * y < d,
    "pile": lambda x, y, d: 3 * abs(2 * x - d) < 2 * (d - y),
}

# With u = U / L and v = V / L.
SHAPE_TESTS = {
    "roundel": lambda u, v, l: u * u + v * v <= l * l,
    "annulet": lambda u, v, l: l * l <= 4 * (u * u + v * v) <= 4 * l * l,
    "lozenge": lambda u, v, l: u + v <= l,
    "mascle": lambda u, v, l: l <= 2 * (u + v) <= 2 * l,
    "billet": lambda u, v, l: 2 * u <= l and v <= l,
    "crosslet": lambda u, v, l: (u <= l and v <= l
                                 and (3 * u <= l or 3 * v <= l)),
}

# Centres of a group by itself: (denominator, centres), and 1 / size.
LONE_GROUPS = {
    1: (2, [(1, 1)], 4),
    2: (4, [(1, 2), (3, 2)], 5),
    3: (4, [(1, 1), (3, 1), (2, 3)], 6),
    4: (4, [(1, 1), (3, 1), (1, 3), (3, 3)], 6),
    5: (4, [(1, 1), (3, 1), (2, 2), (1, 3), (3, 3)], 8),
    6: (8, [(2, 2), (4, 2), (6, 2), (3, 4), (5, 4), (4, 6)], 10),
}


def row_points(m):
    return [Fraction(2 * i - 1, 2 * m) for i in range(1, m + 1)]


def placed_centres(count, layout):
    """Centres as Fractions for all layouts except a lone group."""
    sixth, half = Fraction(1, 6), Fraction(1, 2)
    fixed = {"chief": sixth, "fess": half, "base": 5 * sixth}
    if layout in fixed:
        return [(t, fixed[layout]) for t in row_points(count)]
    if layout == "pale":
        return [(half, t) for t in row_points(count)]
    if layout == "bend":
        return [(t, t) for t in row_points(count)]
    if layout == "bend sinister":
        return [(1 - t, t) for t in row_points(count)]
    first, second = row_points((count + 1) // 2), row_points(count // 2)
    if layout == "rows":
        return ([(t, sixth) for t in first]
                + [(t, 5 * sixth) for t in second])
    return [(sixth, t) for t in first] + [(5 * sixth, t) for t in second]


class Group:
    """Some equal shapes with fixed centres."""

    def __init__(self, count, shape, colour, layout=None):
        self.count = count          # None for "a"
        self.shape = shape
        self.colour = colour
        n = count or 1
        if layout is None:
            denominator, centres, self.scale = LONE_GROUPS[n]
            self.centres = [(x, y, denominator) for x, y in centres]
        else:
            self.scale = 2 * n + 6
            self.centres = []
            for cx, cy in placed_centres(n, layout):
                denominator = cx.denominator * cy.denominator
                self.centres.append((int(cx * denominator),
                                     int(cy * denominator), denominator))

    def covers(self, x, y, d):
        test = SHAPE_TESTS[self.shape]
        for cx, cy, e in self.centres:
            u = abs(x * e - cx * d) * self.scale
            v = abs(y * e - cy * d) * self.scale
            if u <= d * e and v <= d * e and test(u, v, d * e):
                return True
        return False

    def words(self):
        if self.count is None:
            return ["a", self.shape, self.colour]
        return [str(self.count), self.shape + "s", self.colour]


# ------------------------------------------------------------------- arms

class OrdinaryCharge:
    def __init__(self, ordinary, colour, charged, between):
        self.ordinary = ordinary
        self.colour = colour
        self.charged = charged
        self.between = between

    def colour_at(self, x, y, d):
        if self.between and self.between.covers(x, y, d):
            return self.between.colour
        if self.charged and self.charged.covers(x, y, d):
            return self.charged.colour
        if ORDINARIES[self.ordinary](x, y, d):
            return self.colour
        return None

    def words(self):
        words = ["a", self.ordinary, self.colour]
        if self.charged:
            words += ["charged", "with"] + self.charged.words()
        if self.between:
            words += ["between"] + self.between.words()
        return words


class GroupCharge:
    def __init__(self, group, where):
        self.group = group
        self.where = where

    def colour_at(self, x, y, d):
        return self.group.colour if self.group.covers(x, y, d) else None

    def words(self):
        words = self.group.words()
        return words + ["in", self.where] if self.where else words


class Plain:
    """Arms made of a field and charges."""
    parts = 1

    def __init__(self, kind, line, number, tinctures, charges):
        self.kind = kind            # None, "per", "quarterly" or a stripe
        self.line = line            # key of FIELD_TESTS
        self.number = number
        self.tinctures = tinctures
        self.charges = charges

    def tincture_at(self, x, y, d):
        if self.kind is None:
            field, other = self.tinctures[0], self.tinctures[0]
        else:
            first, second = self.tinctures
            if FIELD_TESTS[self.line](x, y, d, self.number):
                field, other = first, second
            else:
                field, other = second, first
        for charge in reversed(self.charges):
            colour = charge.colour_at(x, y, d)
            if colour is not None:
                return other if colour == COUNTER else colour
        return field

    def words(self):
        if self.kind is None:
            words = [self.tinctures[0]]
        else:
            if self.kind == "per":
                words = ["per", self.line]
            elif self.kind == "quarterly":
                words = ["quarterly"]
            else:
                words = [self.kind, "of", str(self.number)]
            words += [self.tinctures[0], "and", self.tinctures[1]]
        for charge in self.charges:
            words += [","] + charge.words()
        return words

    def breaches(self):
        def same_class(a, b):
            return ((a in METALS and b in METALS)
                    or (a in COLOURS and b in COLOURS))

        def on_field(colour):
            return all(same_class(colour, t) for t in self.tinctures)

        def on_the_field(thing):
            return " ".join(thing) + " on the field"

        lines = []
        for charge in self.charges:
            if isinstance(charge, GroupCharge):
                if on_field(charge.group.colour):
                    lines.append(on_the_field(charge.group.words()))
                continue
            ordinary = ["a", charge.ordinary, charge.colour]
            if on_field(charge.colour):
                lines.append(on_the_field(ordinary))
            if charge.charged and same_class(charge.charged.colour,
                                             charge.colour):
                lines.append(" ".join(charge.charged.words()
                                      + ["on"] + ordinary))
            if charge.between and on_field(charge.between.colour):
                lines.append(on_the_field(charge.between.words()))
        return lines


class Split:
    """Impaled or quartered arms."""

    def __init__(self, kind, members):
        self.kind = kind
        self.members = members
        self.parts = sum(m.parts for m in members)

    def tincture_at(self, x, y, d):
        right = 2 * x >= d
        x = 2 * x - d if right else 2 * x
        if self.kind == "impale":
            return self.members[right].tincture_at(x, y, d)
        low = 2 * y >= d
        y = 2 * y - d if low else 2 * y
        return self.members[2 * low + right].tincture_at(x, y, d)

    def words(self):
        words = [self.kind]
        for member in self.members:
            words += ["("] + member.words() + [")"]
        return words

    def breaches(self):
        return [line for m in self.members for line in m.breaches()]


def picture(arms, width, height):
    """Rows of tinctures."""
    d = 2 * width * height
    return [[arms.tincture_at((2 * c + 1) * height, (2 * r + 1) * width, d)
             for c in range(width)] for r in range(height)]


# ---------------------------------------------------------------- parsing

class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


def tokenize(line, start):
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(line, pos)
        if not match:
            raise CommandError("column %d: unexpected character %s"
                               % (pos + 1, line[pos]))
        tokens.append(Token(match.lastgroup, match.group(), pos + 1))
        pos = match.end()
    return tokens


class Parser:
    """Parses a definition; semantic errors are collected in self.errors."""

    def __init__(self, tokens, end_column, known):
        self.tokens = tokens
        self.pos = 0
        self.end_column = end_column
        self.known = known
        self.errors = []

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def fail(self):
        token = self.peek()
        if token is None:
            raise CommandError("column %d: unexpected end of line"
                               % self.end_column)
        raise CommandError("column %d: unexpected %s"
                           % (token.column, token.text))

    def accept(self, *texts):
        token = self.peek()
        if token is not None and token.text in texts:
            self.pos += 1
            return token
        return None

    def expect(self, *texts):
        return self.accept(*texts) or self.fail()

    def expect_kind(self, kind):
        token = self.peek()
        if token is None or token.kind != kind:
            self.fail()
        self.pos += 1
        return token

    def error(self, token, message):
        self.errors.append((token.column, message))

    def number(self, low, high):
        token = self.expect_kind("number")
        value = int(token.text)
        if not low <= value <= high:
            self.error(token, token.text + " is out of range")
            value = low
        return value

    def definition(self):
        name = self.expect_kind("name")
        self.expect("=")
        arms = self.arms()
        if self.peek() is not None:
            self.fail()
        return name.text, arms

    def arms(self):
        kind = self.accept("impale", "quarter")
        if kind:
            count = 2 if kind.text == "impale" else 4
            return Split(kind.text, [self.part() for _ in range(count)])
        field = self.field()
        charges = []
        while self.accept(","):
            charges.append(self.charge(field[0] is None))
        return Plain(*field, charges)

    def part(self):
        if self.accept("("):
            arms = self.arms()
            self.expect(")")
            return arms
        token = self.expect_kind("name")
        if token.text not in self.known:
            self.error(token, "unknown arms " + token.text)
            return Plain(None, None, None, ["or"], [])
        return self.known[token.text]

    def tincture(self):
        return self.expect(*TINCTURES).text

    def two_tinctures(self):
        first = self.tincture()
        self.expect("and")
        return [first, self.tincture()]

    def bend_name(self, word):
        """Join "bend sinister" into one name."""
        if word == "bend" and self.accept("sinister"):
            return "bend sinister"
        return word

    def field(self):
        if self.accept("per"):
            line = self.bend_name(self.expect(
                "pale", "fess", "bend", "chevron", "saltire").text)
            return "per", line, None, self.two_tinctures()
        if self.accept("quarterly"):
            return "quarterly", "quarterly", None, self.two_tinctures()
        stripes = self.accept(*STRIPES)
        if stripes:
            self.expect("of")
            number = self.number(2, 20)
            return stripes.text, stripes.text, number, self.two_tinctures()
        return None, None, None, [self.tincture()]

    def colour(self, plain_field):
        token = self.expect(*TINCTURES, COUNTER)
        if token.text == COUNTER and plain_field:
            self.error(token, "nothing to counterchange")
        return token.text

    def shape_group(self, plain_field, layout):
        """The rest of "a SHAPE COLOUR", after the "a"."""
        shape = self.expect(*SHAPES).text
        return Group(None, shape, self.colour(plain_field), layout)

    def many(self, plain_field, layout):
        count = self.number(2, 6)
        shape = self.expect(*[s + "s" for s in SHAPES]).text[:-1]
        return Group(count, shape, self.colour(plain_field), layout)

    def group(self, plain_field, layout):
        if self.accept("a"):
            return self.shape_group(plain_field, layout)
        return self.many(plain_field, layout)

    def charge(self, plain_field):
        if not self.accept("a"):
            return self.placed(self.many(plain_field, None))
        token = self.peek()
        if token is not None and token.text in SHAPES:
            return self.placed(self.shape_group(plain_field, None))
        names = [n for n in ORDINARIES if n != "bend sinister"]
        ordinary = self.bend_name(self.expect(*names).text)
        colour = self.colour(plain_field)
        charged = between = None
        word = self.accept("charged")
        if word:
            if ordinary not in CHARGEABLE:
                self.error(word, "a %s cannot be charged" % ordinary)
            self.expect("with")
            layout = ordinary if ordinary in CHARGEABLE else "fess"
            charged = self.group(plain_field, layout)
        word = self.accept("between")
        if word:
            if ordinary not in TWO_SIDED:
                self.error(word, "nothing goes on both sides of a " + ordinary)
            layout = "columns" if ordinary == "pale" else "rows"
            between = self.many(plain_field, layout)
        return OrdinaryCharge(ordinary, colour, charged, between)

    def placed(self, group):
        """A group by itself, which may be followed by "in WHERE"."""
        if not self.accept("in"):
            return GroupCharge(group, None)
        where = self.expect(*WHERE).text
        moved = Group(group.count, group.shape, group.colour, where)
        return GroupCharge(moved, where)


# --------------------------------------------------------------- commands

def percent(points):
    hundredths = (points * 20000 + PICTURE ** 2) // (2 * PICTURE ** 2)
    return "%d.%02d%%" % divmod(hundredths, 100)


class Herald:
    FIELDS = {"list": 0, "write": 1, "draw": 3, "area": 1, "rule": 1,
              "compare": 2, "nearest": 1, "closest": 0}

    def __init__(self):
        self.arms = {}          # in order of first definition
        self.codes = {}         # Arms object -> picture as a bit set

    def run(self, line):
        fields = line.split()
        command = fields[0]
        if command == "arms":
            self.define(line)
            return []
        if command not in self.FIELDS:
            raise CommandError("unknown command " + command)
        args = fields[1:]
        if len(args) != self.FIELDS[command]:
            raise CommandError("wrong number of fields")
        if command == "draw":
            sizes = []
            for field in args[1:]:
                if (not re.fullmatch(r"[0-9]+", field)
                        or not 1 <= int(field) <= 80):
                    raise CommandError("bad number " + field)
                sizes.append(int(field))
            names, args = args[:1], args[:1] + sizes
        else:
            names = args
        for name in names:
            if name not in self.arms:
                raise CommandError("unknown arms " + name)
        return getattr(self, "do_" + command)(*args)

    def define(self, line):
        start = line.index("arms") + len("arms")
        parser = Parser(tokenize(line, start), len(line.rstrip()) + 1,
                        self.arms)
        name, arms = parser.definition()
        if parser.errors:
            column, message = min(parser.errors)
            raise CommandError("column %d: %s" % (column, message))
        if arms.parts > MAX_PARTS:
            raise CommandError("more than 16 parts")
        self.arms[name] = arms

    def code(self, name):
        """The 60 by 60 picture with one bit of eight set for every point."""
        arms = self.arms[name]
        if arms not in self.codes:
            data = bytes(1 << TINCTURES.index(t)
                         for row in picture(arms, PICTURE, PICTURE)
                         for t in row)
            self.codes[arms] = int.from_bytes(data, "big")
        return self.codes[arms]

    def difference(self, first, second):
        return (self.code(first) ^ self.code(second)).bit_count() // 2

    def comparison(self, first, second, points):
        return ["%s and %s: %d of 3600 points differ, %s"
                % (first, second, points, percent(points))]

    def do_list(self):
        return ["%s: %d parts" % (name, arms.parts)
                for name, arms in self.arms.items()] or ["no arms"]

    def do_write(self, name):
        return [" ".join(self.arms[name].words()).replace(" ,", ",")]

    def do_draw(self, name, width, height):
        return ["".join(LETTERS[t] for t in row)
                for row in picture(self.arms[name], width, height)]

    def do_area(self, name):
        code = self.code(name)
        data = code.to_bytes(PICTURE * PICTURE, "big")
        counts = [(data.count(1 << i), i) for i in range(len(TINCTURES))]
        counts.sort(key=lambda item: (-item[0], item[1]))
        return [", ".join("%s %s" % (TINCTURES[i], percent(n))
                          for n, i in counts if n)]

    def do_rule(self, name):
        return self.arms[name].breaches() or ["rule kept"]

    def do_compare(self, first, second):
        return self.comparison(first, second, self.difference(first, second))

    def do_nearest(self, name):
        others = [other for other in self.arms if other != name]
        if not others:
            raise CommandError("no other arms")
        best = min(others, key=lambda other: self.difference(name, other))
        return self.comparison(name, best, self.difference(name, best))

    def do_closest(self):
        names = list(self.arms)
        if len(names) < 2:
            raise CommandError("fewer than two arms")
        codes = [self.code(n) for n in names]
        best = None
        for i, first in enumerate(codes):
            for j in range(i + 1, len(codes)):
                points = (first ^ codes[j]).bit_count() // 2
                if best is None or points < best[0]:
                    best = points, i, j
        points, i, j = best
        return self.comparison(names[i], names[j], points)


def main():
    herald = Herald()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            for text in herald.run(line):
                print(text)
        except CommandError as error:
            print("line %d: %s" % (number, error))


if __name__ == "__main__":
    main()
