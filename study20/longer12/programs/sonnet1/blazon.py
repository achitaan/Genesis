#!/usr/bin/env python3
"""Read descriptions of coats of arms, draw them and compare them.

Drawing uses only integers: a point is (X, Y) with x = X / q and y = Y / q.
"""
import re
import sys

TINCTURES = ("or", "argent", "gules", "azure", "sable", "vert", "purpure",
             "ermine")
LETTERS = dict(zip(TINCTURES, "OAGBSVPE"))
METALS = {"or", "argent"}
COLOURS = {"gules", "azure", "sable", "vert", "purpure"}
LINES = ("pale", "fess", "bend", "bend sinister", "chevron", "saltire")
STRIPES = ("paly", "barry", "bendy", "chequy")
ORDINARIES = ("chief", "base", "pale", "fess", "bend", "bend sinister",
              "cross", "saltire", "chevron", "bordure", "canton", "pile")
CHARGEABLE = ("chief", "base", "pale", "fess", "bend", "bend sinister")
BETWEEN = ("fess", "chevron", "pale")
SHAPES = ("roundel", "annulet", "lozenge", "mascle", "billet", "crosslet")
PLURALS = tuple(s + "s" for s in SHAPES)
WHERES = ("chief", "fess", "base", "pale")
TOKEN_RE = re.compile(r"[A-Z][A-Za-z]*|[a-z]+|[0-9]+|[(),=]")
NAME_RE = re.compile(r"[A-Z][A-Za-z]*")
UNIT = 120  # a multiple of every denominator of a shape centre
AREA_SIZE = 60


class Failure(Exception):
    """An error message to print for the current line."""


def fail_at(column, text):
    raise Failure("column %d: %s" % (column, text))


# ---------------------------------------------------------------- model

class Field:
    def __init__(self, kind, first, second=None, count=0):
        self.kind, self.count = kind, count  # kind: plain, a LINE, ...
        self.first = first
        self.second = second or first

    def is_first(self, x, y, q):
        kind, n = self.kind, self.count
        if kind == "plain":
            return True
        if kind == "pale":
            return 2 * x < q
        if kind == "fess":
            return 2 * y < q
        if kind == "bend":
            return y < x
        if kind == "bend sinister":
            return x + y < q
        if kind == "chevron":
            return 2 * y - q < abs(2 * x - q)
        if kind == "saltire":
            return abs(2 * y - q) > abs(2 * x - q)
        if kind == "quarterly":
            return (2 * x < q) == (2 * y < q)
        if kind == "paly":
            return n * x // q % 2 == 0
        if kind == "barry":
            return n * y // q % 2 == 0
        if kind == "bendy":
            return n * (y + q - x) // (2 * q) % 2 == 0
        return (n * x // q + n * y // q) % 2 == 0

    def write(self):
        if self.kind == "plain":
            return self.first
        if self.kind == "quarterly":
            head = "quarterly"
        elif self.kind in STRIPES:
            head = "%s of %d" % (self.kind, self.count)
        else:
            head = "per " + self.kind
        return "%s %s and %s" % (head, self.first, self.second)


ORDINARY_TESTS = {
    "chief": lambda x, y, q: 3 * y < q,
    "base": lambda x, y, q: 3 * y >= 2 * q,
    "pale": lambda x, y, q: q <= 3 * x < 2 * q,
    "fess": lambda x, y, q: q <= 3 * y < 2 * q,
    "bend": lambda x, y, q: 5 * abs(x - y) < q,
    "bend sinister": lambda x, y, q: 5 * abs(x + y - q) < q,
    "cross": lambda x, y, q: 4 * abs(2 * x - q) < q or 4 * abs(2 * y - q) < q,
    "saltire": lambda x, y, q: 8 * abs(x - y) < q or 8 * abs(x + y - q) < q,
    "chevron": lambda x, y, q: 0 <= 4 * y - q - abs(4 * x - 2 * q) < q,
    "bordure": lambda x, y, q: 10 * min(x, y, q - x, q - y) < q,
    "canton": lambda x, y, q: 3 * x < q and 3 * y < q,
    "pile": lambda x, y, q: 3 * abs(2 * x - q) < 2 * (q - y),
}

# Each test gets a = u * q and b = v * q.
SHAPE_TESTS = {
    "roundel": lambda a, b, q: a * a + b * b <= q * q,
    "annulet": lambda a, b, q: q * q <= 4 * (a * a + b * b)
    and a * a + b * b <= q * q,
    "lozenge": lambda a, b, q: a + b <= q,
    "mascle": lambda a, b, q: q <= 2 * (a + b) and a + b <= q,
    "billet": lambda a, b, q: 2 * a <= q and b <= q,
    "crosslet": lambda a, b, q: a <= q and b <= q
    and (3 * a <= q or 3 * b <= q),
}


def parts_of_unit(i, m):
    """t = (2i - 1) / (2m) in units of 1 / UNIT, i counted from 0."""
    return (2 * i + 1) * UNIT // (2 * m)


def standalone_layout(n):
    """Centres (in units of 1 / UNIT) and 1 / size of a free group."""
    def eighths(*points):
        return [(a * UNIT // 8, b * UNIT // 8) for a, b in points]

    quarters = ((2, 2), (6, 2))
    lower = ((2, 6), (6, 6))
    if n == 1:
        return eighths((4, 4)), 4
    if n == 2:
        return eighths((2, 4), (6, 4)), 5
    if n == 3:
        return eighths(*quarters, (4, 6)), 6
    if n == 4:
        return eighths(*quarters, *lower), 6
    if n == 5:
        return eighths(*quarters, (4, 4), *lower), 8
    return eighths((2, 2), (4, 2), (6, 2), (3, 4), (5, 4), (4, 6)), 10


def row_layout(n, place):
    sixth, middle, last = UNIT // 6, UNIT // 2, 5 * UNIT // 6
    points = []
    for i in range(n):
        t = parts_of_unit(i, n)
        points.append({"chief": (t, sixth), "fess": (t, middle),
                       "base": (t, last), "pale": (middle, t),
                       "bend": (t, t), "bend sinister": (UNIT - t, t)}[place])
    return points, 2 * n + 6


def between_layout(n, ordinary):
    first = (n + 1) // 2
    points = []
    for row, m in enumerate((first, n - first)):
        side = UNIT // 6 if row == 0 else 5 * UNIT // 6
        for i in range(m):
            t = parts_of_unit(i, m)
            points.append((side, t) if ordinary == "pale" else (t, side))
    return points, 2 * n + 6


class Group:
    def __init__(self, count, shape, colour):
        self.count, self.shape, self.colour = count, shape, colour

    def write(self):
        if self.count == 1:
            return "a %s %s" % (self.shape, self.colour)
        return "%d %ss %s" % (self.count, self.shape, self.colour)

    def test(self, layout):
        """A function telling whether the laid out group covers a point."""
        points, k = layout
        shape = SHAPE_TESTS[self.shape]

        def covers(x, y, q):
            unit = q // UNIT
            return any(shape(abs(x - cx * unit) * k, abs(y - cy * unit) * k, q)
                       for cx, cy in points)

        return covers


class Charge:
    """An ordinary with what is on and around it, or a group by itself."""

    def __init__(self, ordinary=None, colour=None, charged=None,
                 between=None, group=None, where=None):
        self.ordinary, self.colour = ordinary, colour
        self.charged, self.between = charged, between
        self.group, self.where = group, where

    def layers(self):
        """[(covering test, colour)], lowest first."""
        if self.group:
            n = self.group.count
            layout = (row_layout(n, self.where) if self.where
                      else standalone_layout(n))
            return [(self.group.test(layout), self.group.colour)]
        result = [(ORDINARY_TESTS[self.ordinary], self.colour)]
        if self.charged:
            layout = row_layout(self.charged.count, self.ordinary)
            result.append((self.charged.test(layout), self.charged.colour))
        if self.between:
            layout = between_layout(self.between.count, self.ordinary)
            result.append((self.between.test(layout), self.between.colour))
        return result

    def write(self):
        if self.group:
            text = self.group.write()
            return text + (" in " + self.where if self.where else "")
        text = "a %s %s" % (self.ordinary, self.colour)
        if self.charged:
            text += " charged with " + self.charged.write()
        if self.between:
            text += " between " + self.between.write()
        return text


class Plain:
    """Arms that begin with a field."""
    parts = 1

    def __init__(self, field, charges):
        self.field, self.charges = field, charges
        self._layers = None

    def tincture(self, x, y, q):
        if self._layers is None:
            self._layers = [layer for c in self.charges for layer in c.layers()]
            self._layers.reverse()
        for covers, colour in self._layers:
            if covers(x, y, q):
                if colour != "counterchanged":
                    return colour
                first = self.field.is_first(x, y, q)
                return self.field.second if first else self.field.first
        first = self.field.is_first(x, y, q)
        return self.field.first if first else self.field.second

    def write(self):
        return ", ".join([self.field.write()]
                         + [c.write() for c in self.charges])

    def breaches(self):
        field = {self.field.first, self.field.second}

        def breaks(colour, under):
            return any(colour in kind and under <= kind
                       for kind in (METALS, COLOURS))

        found = []
        for charge in self.charges:
            if charge.group:
                if breaks(charge.group.colour, field):
                    found.append(charge.group.write() + " on the field")
                continue
            ordinary = "a %s %s" % (charge.ordinary, charge.colour)
            if breaks(charge.colour, field):
                found.append(ordinary + " on the field")
            if charge.charged and breaks(charge.charged.colour,
                                         {charge.colour}):
                found.append("%s on %s" % (charge.charged.write(), ordinary))
            if charge.between and breaks(charge.between.colour, field):
                found.append(charge.between.write() + " on the field")
        return found


class Divided:
    """Impaled or quartered arms."""

    def __init__(self, kind, children):
        self.kind, self.children = kind, children
        self.parts = sum(c.parts for c in children)

    def tincture(self, x, y, q):
        index = 0
        if 2 * x < q:
            x = 2 * x
        else:
            x, index = 2 * x - q, 1
        if self.kind == "quarter":
            if 2 * y < q:
                y = 2 * y
            else:
                y, index = 2 * y - q, index + 2
        return self.children[index].tincture(x, y, q)

    def write(self):
        return " ".join([self.kind]
                        + ["( %s )" % c.write() for c in self.children])

    def breaches(self):
        return [line for c in self.children for line in c.breaches()]


def picture(arms, width, height):
    q = UNIT * 2 * width * 2 * height
    step_x, step_y = q // (2 * width), q // (2 * height)
    return ["".join(LETTERS[arms.tincture((2 * c + 1) * step_x,
                                          (2 * r + 1) * step_y, q)]
                    for c in range(width))
            for r in range(height)]


# ---------------------------------------------------------------- parsing

def tokenize(line, start):
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN_RE.match(line, pos)
        if not match:
            fail_at(pos + 1, "unexpected character " + line[pos])
        tokens.append((match.group(), pos + 1))
        pos = match.end()
    return tokens


class Parser:
    def __init__(self, line, start, arms):
        self.tokens = tokenize(line, start)
        self.end_column = len(line.rstrip(" ")) + 1
        self.arms = arms
        self.pos = 0
        self.errors = []

    def peek(self):
        return self.tokens[self.pos][0] if self.pos < len(self.tokens) else None

    def take(self):
        if self.pos >= len(self.tokens):
            fail_at(self.end_column, "unexpected end of line")
        self.pos += 1
        return self.tokens[self.pos - 1]

    def unexpected(self, token):
        fail_at(token[1], "unexpected " + token[0])

    def one_of(self, choices):
        token = self.take()
        if token[0] not in choices:
            self.unexpected(token)
        return token[0]

    def accept(self, text):
        """Consume the next token if it is text; return its column or None."""
        if self.peek() == text:
            return self.take()[1]
        return None

    def number(self, high):
        text, column = self.take()
        if not text.isdigit():
            self.unexpected((text, column))
        if not 2 <= int(text) <= high:
            self.errors.append((column, text + " is out of range"))
        return int(text)

    def definition(self):
        token = self.take()
        if not NAME_RE.fullmatch(token[0]):
            self.unexpected(token)
        self.one_of(("=",))
        arms = self.parse_arms()
        if self.pos < len(self.tokens):
            self.unexpected(self.tokens[self.pos])
        if self.errors:
            fail_at(*min(self.errors))
        if arms.parts > 16:
            raise Failure("more than 16 parts")
        return token[0], arms

    def parse_arms(self):
        for kind, count in (("impale", 2), ("quarter", 4)):
            if self.accept(kind):
                return Divided(kind, [self.part() for _ in range(count)])
        field = self.field()
        charges = []
        while self.accept(","):
            charges.append(self.charge(field))
        return Plain(field, charges)

    def part(self):
        text, column = self.take()
        if text == "(":
            arms = self.parse_arms()
            self.one_of((")",))
            return arms
        if not NAME_RE.fullmatch(text):
            self.unexpected((text, column))
        if text in self.arms:
            return self.arms[text]
        self.errors.append((column, "unknown arms " + text))
        return Plain(Field("plain", "or"), [])

    def line_name(self, choices):
        """One of choices, where "bend sinister" is two words."""
        name = self.one_of(choices)
        if name == "bend" and self.accept("sinister"):
            name = "bend sinister"
        return name

    def tincture_pair(self):
        first = self.one_of(TINCTURES)
        self.one_of(("and",))
        return first, self.one_of(TINCTURES)

    def field(self):
        word = self.one_of(TINCTURES + STRIPES + ("per", "quarterly"))
        if word in TINCTURES:
            return Field("plain", word)
        if word == "per":
            line = self.line_name(LINES)
            return Field(line, *self.tincture_pair())
        if word == "quarterly":
            return Field(word, *self.tincture_pair())
        self.one_of(("of",))
        count = self.number(20)
        return Field(word, *self.tincture_pair(), count=count)

    def colour(self, field):
        column = self.tokens[self.pos][1] if self.peek() else 0
        colour = self.one_of(TINCTURES + ("counterchanged",))
        if colour == "counterchanged" and field.kind == "plain":
            self.errors.append((column, "nothing to counterchange"))
        return colour

    def many(self, field):
        count = self.number(6)
        shape = self.one_of(PLURALS)[:-1]
        return Group(count, shape, self.colour(field))

    def group(self, field):
        if self.accept("a"):
            shape = self.one_of(SHAPES)
            return Group(1, shape, self.colour(field))
        return self.many(field)

    def charge(self, field):
        if self.accept("a"):
            name = self.line_name(ORDINARIES + SHAPES)
            if name not in SHAPES:
                return self.ordinary(name, field)
            group = Group(1, name, self.colour(field))
        else:
            group = self.many(field)
        where = self.one_of(WHERES) if self.accept("in") else None
        return Charge(group=group, where=where)

    def ordinary(self, name, field):
        charge = Charge(name, self.colour(field))
        column = self.accept("charged")
        if column:
            if name not in CHARGEABLE:
                self.errors.append((column, "a %s cannot be charged" % name))
            self.one_of(("with",))
            charge.charged = self.group(field)
        column = self.accept("between")
        if column:
            if name not in BETWEEN:
                self.errors.append(
                    (column, "nothing goes on both sides of a " + name))
            charge.between = self.many(field)
        return charge


# ---------------------------------------------------------------- commands

def percent(points):
    hundredths = (points * 20000 + AREA_SIZE ** 2) // (2 * AREA_SIZE ** 2)
    return "%d.%02d%%" % divmod(hundredths, 100)


class Herald:
    FIELDS = {"list": 0, "write": 1, "draw": 3, "area": 1, "rule": 1,
              "compare": 2, "nearest": 1, "closest": 0}

    def __init__(self):
        self.arms = {}  # keeps the order of first definition
        self.pictures = {}

    def points(self, name):
        """The 60 by 60 picture of the arms as one string."""
        arms = self.arms[name]
        if arms not in self.pictures:
            self.pictures[arms] = "".join(picture(arms, AREA_SIZE, AREA_SIZE))
        return self.pictures[arms]

    def difference(self, a, b):
        return sum(map(str.__ne__, self.points(a), self.points(b)))

    def comparison(self, a, b, count):
        return "%s and %s: %d of %d points differ, %s" % (
            a, b, count, AREA_SIZE ** 2, percent(count))

    def run(self, line):
        words = list(re.finditer(r"[^ ]+", line))
        command = words[0].group()
        if command == "arms":
            name, arms = Parser(line, words[0].end(), self.arms).definition()
            self.arms[name] = arms
            return []
        if command not in self.FIELDS:
            raise Failure("unknown command " + command)
        fields = [w.group() for w in words[1:]]
        if len(fields) != self.FIELDS[command]:
            raise Failure("wrong number of fields")
        names, sizes = fields, []
        if command == "draw":
            names = fields[:1]
            for field in fields[1:]:
                if not (re.fullmatch("[0-9]+", field)
                        and 1 <= int(field) <= 80):
                    raise Failure("bad number " + field)
                sizes.append(int(field))
        for name in names:
            if name not in self.arms:
                raise Failure("unknown arms " + name)
        return getattr(self, "do_" + command)(*names, *sizes)

    def do_list(self):
        return ["%s: %d parts" % (n, a.parts)
                for n, a in self.arms.items()] or ["no arms"]

    def do_write(self, name):
        return [self.arms[name].write()]

    def do_draw(self, name, width, height):
        return picture(self.arms[name], width, height)

    def do_area(self, name):
        points = self.points(name)
        counts = [(points.count(LETTERS[t]), t) for t in TINCTURES]
        counts.sort(key=lambda item: -item[0])
        return [", ".join("%s %s" % (t, percent(n)) for n, t in counts if n)]

    def do_rule(self, name):
        return self.arms[name].breaches() or ["rule kept"]

    def do_compare(self, a, b):
        return [self.comparison(a, b, self.difference(a, b))]

    def do_nearest(self, name):
        others = [n for n in self.arms if n != name]
        if not others:
            raise Failure("no other arms")
        counts = [self.difference(name, n) for n in others]
        best = counts.index(min(counts))
        return [self.comparison(name, others[best], counts[best])]

    def do_closest(self):
        names = list(self.arms)
        if len(names) < 2:
            raise Failure("fewer than two arms")
        best = None
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                count = self.difference(a, b)
                if best is None or count < best[0]:
                    best = count, a, b
        return [self.comparison(best[1], best[2], best[0])]


def main():
    sys.setrecursionlimit(20000)
    herald = Herald()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip("\r")
        text = line.strip(" ")
        if not text or text.startswith("#"):
            continue
        try:
            for out in herald.run(line):
                print(out)
        except Failure as error:
            print("line %d: %s" % (number, error))


if __name__ == "__main__":
    main()
