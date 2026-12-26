"""Read descriptions of coats of arms, draw them and compare them."""

import re
import sys
from collections import Counter
from functools import cached_property

LETTERS = {"or": "O", "argent": "A", "gules": "G", "azure": "B",
           "sable": "S", "vert": "V", "purpure": "P", "ermine": "E"}
TINCTURES = list(LETTERS)
METALS = {"or", "argent"}
COUNTERCHANGED = "counterchanged"

LINES = ["pale", "fess", "bend", "chevron", "saltire"]      # + bend sinister
STRIPES = ["paly", "barry", "bendy", "chequy"]
ORDINARIES = ["chief", "base", "pale", "fess", "bend", "cross", "saltire",
              "chevron", "bordure", "canton", "pile"]       # + bend sinister
CHARGEABLE = {"chief", "base", "pale", "fess", "bend", "bend sinister"}
WITH_SIDES = {"fess", "chevron", "pale"}
SHAPES = ["roundel", "annulet", "lozenge", "mascle", "billet", "crosslet"]
PLURALS = {shape + "s": shape for shape in SHAPES}
PLACES = ["chief", "fess", "base", "pale"]

MAX_PARTS = 16
MAX_SIDE = 80
STANDARD = 60               # side of the picture used for comparisons
POINTS = STANDARD * STANDARD


class CommandError(Exception):
    """A command that fails; the text is the message to print."""


# ---------------------------------------------------------------- geometry
# A point is given by whole numbers x, y and d and stands for x/d, y/d.

FIELD_TESTS = {
    "per pale": lambda x, y, d, n: 2 * x < d,
    "per fess": lambda x, y, d, n: 2 * y < d,
    "per bend": lambda x, y, d, n: y < x,
    "per bend sinister": lambda x, y, d, n: x + y < d,
    "per chevron": lambda x, y, d, n: 2 * y - d < abs(2 * x - d),
    "per saltire": lambda x, y, d, n: abs(2 * y - d) > abs(2 * x - d),
    "quarterly": lambda x, y, d, n: (2 * x < d) == (2 * y < d),
    "paly": lambda x, y, d, n: n * x // d % 2 == 0,
    "barry": lambda x, y, d, n: n * y // d % 2 == 0,
    "bendy": lambda x, y, d, n: n * (y + d - x) // (2 * d) % 2 == 0,
    "chequy": lambda x, y, d, n: (n * x // d + n * y // d) % 2 == 0,
}

ORDINARY_TESTS = {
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

# Here u and v are whole numbers that stand for u/s and v/s.
SHAPE_TESTS = {
    "roundel": lambda u, v, s: u * u + v * v <= s * s,
    "annulet": lambda u, v, s: s * s <= 4 * (u * u + v * v) <= 4 * s * s,
    "lozenge": lambda u, v, s: u + v <= s,
    "mascle": lambda u, v, s: s <= 2 * (u + v) <= 2 * s,
    "billet": lambda u, v, s: 2 * u <= s and v <= s,
    "crosslet": lambda u, v, s: u <= s and v <= s and 3 * min(u, v) <= s,
}

# Centres are whole numbers of 1/UNIT; all that occur can be written so.
UNIT = 120
Q1, HALF, Q3 = UNIT // 4, UNIT // 2, 3 * UNIT // 4
E3, E5 = 3 * UNIT // 8, 5 * UNIT // 8
SIXTH, FIVE_SIXTHS = UNIT // 6, 5 * UNIT // 6

# number of shapes: (1 / size, centres), for a group that is a charge itself
FREE_LAYOUTS = {
    1: (4, [(HALF, HALF)]),
    2: (5, [(Q1, HALF), (Q3, HALF)]),
    3: (6, [(Q1, Q1), (Q3, Q1), (HALF, Q3)]),
    4: (6, [(Q1, Q1), (Q3, Q1), (Q1, Q3), (Q3, Q3)]),
    5: (8, [(Q1, Q1), (Q3, Q1), (HALF, HALF), (Q1, Q3), (Q3, Q3)]),
    6: (10, [(Q1, Q1), (HALF, Q1), (Q3, Q1), (E3, HALF), (E5, HALF),
             (HALF, Q3)]),
}


def spread(count):
    return [(2 * i - 1) * UNIT // (2 * count) for i in range(1, count + 1)]


ROWS = {
    "chief": lambda t: (t, SIXTH),
    "fess": lambda t: (t, HALF),
    "base": lambda t: (t, FIVE_SIXTHS),
    "pale": lambda t: (HALF, t),
    "bend": lambda t: (t, t),
    "bend sinister": lambda t: (UNIT - t, t),
}


def row_layout(count, place):
    """Layout of a group in a place or on an ordinary."""
    return 2 * count + 6, [ROWS[place](t) for t in spread(count)]


def side_layout(count, ordinary):
    """Layout of a group on both sides of an ordinary."""
    first = (count + 1) // 2
    centres = ([(t, SIXTH) for t in spread(first)]
               + [(t, FIVE_SIXTHS) for t in spread(count - first)])
    if ordinary == "pale":
        centres = [(x, y) for y, x in centres]
    return 2 * count + 6, centres


# ---------------------------------------------------------------- arms

class Field:
    def __init__(self, kind, first, second, number=None):
        self.kind = kind            # None for a single tincture
        self.first = first
        self.second = second
        self.number = number

    def is_first(self, x, y, d):
        return (self.kind is None
                or FIELD_TESTS[self.kind](x, y, d, self.number))

    def __str__(self):
        if self.kind is None:
            return self.first
        number = "" if self.number is None else f" of {self.number}"
        return f"{self.kind}{number} {self.first} and {self.second}"


class Group:
    """One or more shapes of one colour."""

    def __init__(self, count, shape, colour):
        self.count = count
        self.shape = shape
        self.colour = colour
        self.where = None
        self.set_layout(FREE_LAYOUTS[count])

    def set_layout(self, layout):
        self.scale, self.centres = layout

    def covers(self, x, y, d):
        test = SHAPE_TESTS[self.shape]
        scale = self.scale
        size = UNIT * d
        x *= UNIT
        y *= UNIT
        for cx, cy in self.centres:
            u = abs(x - cx * d) * scale
            if u <= size:
                v = abs(y - cy * d) * scale
                if v <= size and test(u, v, size):
                    return True
        return False

    def __str__(self):
        if self.count == 1:
            return f"a {self.shape} {self.colour}"
        return f"{self.count} {self.shape}s {self.colour}"


class Ordinary:
    def __init__(self, kind, colour):
        self.kind = kind
        self.colour = colour

    def covers(self, x, y, d):
        return ORDINARY_TESTS[self.kind](x, y, d)

    def __str__(self):
        return f"a {self.kind} {self.colour}"


class Charge:
    """An ordinary with its groups, or a group by itself (as main)."""

    def __init__(self, main, on_it=None, beside=None):
        self.main = main
        self.on_it = on_it
        self.beside = beside

    def figures(self):
        """The ordinary and the groups in the order of drawing."""
        return [f for f in (self.main, self.on_it, self.beside) if f]

    def __str__(self):
        text = str(self.main)
        if isinstance(self.main, Group) and self.main.where:
            text += f" in {self.main.where}"
        if self.on_it:
            text += f" charged with {self.on_it}"
        if self.beside:
            text += f" between {self.beside}"
        return text


class Arms:
    """Common to both kinds of arms, which are never changed once made."""

    def picture(self, width, height):
        """The lines of the picture."""
        d = 4 * width * height
        return ["".join(LETTERS[self.tincture_at((2 * c + 1) * 2 * height,
                                                 (2 * r + 1) * 2 * width, d)]
                        for c in range(width))
                for r in range(height)]

    @cached_property
    def standard_picture(self):
        return "".join(self.picture(STANDARD, STANDARD))

    @cached_property
    def masks(self):
        """For each tincture a number with a bit for each of its points."""
        return [int("".join("01"[c == letter] for c in self.standard_picture),
                    2) for letter in LETTERS.values()]

    def difference(self, other):
        """The number of points at which the standard pictures differ."""
        return POINTS - sum((a & b).bit_count()
                            for a, b in zip(self.masks, other.masks))


class PlainArms(Arms):
    """A field with charges."""
    parts = 1

    def __init__(self, field, charges):
        self.field = field
        self.charges = charges
        self.top_down = [f for c in charges for f in c.figures()][::-1]

    def tincture_at(self, x, y, d):
        first = self.field.is_first(x, y, d)
        for figure in self.top_down:
            if figure.covers(x, y, d):
                if figure.colour != COUNTERCHANGED:
                    return figure.colour
                first = not first
                break
        return self.field.first if first else self.field.second

    def rule_breaks(self):
        ground = metal_or_colour(self.field.first)
        if ground != metal_or_colour(self.field.second):
            ground = None
        for charge in self.charges:
            main = metal_or_colour(charge.main.colour)
            if main and main == ground:
                yield f"{charge.main} on the field"
            if charge.on_it:
                if main and main == metal_or_colour(charge.on_it.colour):
                    yield f"{charge.on_it} on {charge.main}"
            if charge.beside:
                if ground and ground == metal_or_colour(charge.beside.colour):
                    yield f"{charge.beside} on the field"

    def __str__(self):
        return ", ".join(map(str, [self.field, *self.charges]))


class DividedArms(Arms):
    """Two (impale) or four (quarter) arms put together."""

    def __init__(self, kind, members):
        self.kind = kind
        self.members = members
        self.parts = sum(member.parts for member in members)

    def tincture_at(self, x, y, d):
        index = 0
        x *= 2
        if x >= d:
            x -= d
            index = 1
        if self.kind == "quarter":
            y *= 2
            if y >= d:
                y -= d
                index += 2
        return self.members[index].tincture_at(x, y, d)

    def rule_breaks(self):
        for member in self.members:
            yield from member.rule_breaks()

    def __str__(self):
        return " ".join([self.kind, *(f"( {m} )" for m in self.members)])


def metal_or_colour(colour):
    """What the rule of tincture sees; None for all it does not apply to."""
    if colour in ("ermine", COUNTERCHANGED):
        return None
    return "metal" if colour in METALS else "colour"


# ---------------------------------------------------------------- tokens

TOKEN = re.compile(r"(?P<name>[A-Z][A-Za-z]*)|(?P<word>[a-z]+)"
                   r"|(?P<number>[0-9]+)|(?P<sign>[(),=])")


class Token:
    def __init__(self, kind, text, column):
        self.kind = kind            # name, word, number, sign or end
        self.text = text
        self.column = column


def tokenize(line, start):
    """Cut line[start:] into tokens; the line has no spaces at its end."""
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(line, pos)
        if not match:
            raise CommandError(
                f"column {pos + 1}: unexpected character {line[pos]}")
        tokens.append(Token(match.lastgroup, match.group(), pos + 1))
        pos = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


# ---------------------------------------------------------------- parser

class Parser:
    """Parses "NAME = ARMS" and collects the errors of its meaning."""

    def __init__(self, tokens, known):
        self.tokens = tokens
        self.pos = 0
        self.known = known          # name -> arms
        self.problems = []          # (column, message)

    # ---- helpers

    @property
    def current(self):
        return self.tokens[self.pos]

    def fail(self):
        token = self.current
        what = "end of line" if token.kind == "end" else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def advance(self):
        token = self.current
        self.pos += 1
        return token

    def expect_kind(self, kind):
        if self.current.kind != kind:
            self.fail()
        return self.advance()

    def expect(self, *texts):
        """The next token, which must be one of these words or signs."""
        if self.current.text not in texts:
            self.fail()
        return self.advance()

    def accept(self, text):
        """The next token if it is this one, else None."""
        return self.advance() if self.current.text == text else None

    def problem(self, token, message):
        self.problems.append((token.column, message))

    def number(self, low, high):
        token = self.expect_kind("number")
        value = int(token.text)
        if not low <= value <= high:
            self.problem(token, f"{token.text} is out of range")
            return low          # any valid value, to go on parsing
        return value

    # ---- the grammar

    def definition(self):
        name = self.expect_kind("name").text
        self.expect("=")
        arms = self.arms()
        self.expect_kind("end")
        if self.problems:
            column, message = min(self.problems)
            raise CommandError(f"column {column}: {message}")
        if arms.parts > MAX_PARTS:
            raise CommandError(f"more than {MAX_PARTS} parts")
        return name, arms

    def arms(self):
        for kind, count in (("impale", 2), ("quarter", 4)):
            if self.accept(kind):
                return DividedArms(kind, [self.part() for _ in range(count)])
        field = self.field()
        charges = []
        while self.accept(","):
            charges.append(self.charge(field))
        return PlainArms(field, charges)

    def part(self):
        if self.current.kind == "name":
            token = self.advance()
            if token.text in self.known:
                return self.known[token.text]
            self.problem(token, f"unknown arms {token.text}")
            return PlainArms(Field(None, "or", "or"), [])
        self.expect("(")
        arms = self.arms()
        self.expect(")")
        return arms

    def field(self):
        if self.current.text in TINCTURES:
            tincture = self.advance().text
            return Field(None, tincture, tincture)
        kind = self.expect("per", "quarterly", *STRIPES).text
        number = None
        if kind == "per":
            kind = "per " + self.bend_or_other(LINES)
        elif kind in STRIPES:
            self.expect("of")
            number = self.number(2, 20)
        first = self.expect(*TINCTURES).text
        self.expect("and")
        return Field(kind, first, self.expect(*TINCTURES).text, number)

    def bend_or_other(self, words):
        """One of the words, or "bend sinister", which is two tokens."""
        word = self.expect(*words).text
        if word == "bend" and self.accept("sinister"):
            return "bend sinister"
        return word

    def colour(self, field):
        token = self.expect(COUNTERCHANGED, *TINCTURES)
        if token.text == COUNTERCHANGED and field.kind is None:
            self.problem(token, "nothing to counterchange")
        return token.text

    def charge(self, field):
        if self.current.kind == "number":
            return self.free_group(self.many(field))
        self.expect("a")
        if self.current.text in SHAPES:
            return self.free_group(self.one_shape(field))
        if self.current.text not in ORDINARIES:
            self.fail()
        return self.ordinary_charge(field)

    def free_group(self, group):
        if self.accept("in"):
            group.where = self.expect(*PLACES).text
            group.set_layout(row_layout(group.count, group.where))
        return Charge(group)

    def ordinary_charge(self, field):
        kind = self.bend_or_other(ORDINARIES)
        ordinary = Ordinary(kind, self.colour(field))
        on_it = beside = None
        charged = self.accept("charged")
        if charged:
            self.expect("with")
            on_it = self.group(field)
            if kind in CHARGEABLE:
                on_it.set_layout(row_layout(on_it.count, kind))
            else:
                self.problem(charged, f"a {kind} cannot be charged")
        between = self.accept("between")
        if between:
            beside = self.many(field)
            if kind in WITH_SIDES:
                beside.set_layout(side_layout(beside.count, kind))
            else:
                self.problem(between,
                             f"nothing goes on both sides of a {kind}")
        return Charge(ordinary, on_it, beside)

    def group(self, field):
        if self.accept("a"):
            return self.one_shape(field)
        return self.many(field)

    def one_shape(self, field):
        shape = self.expect(*SHAPES).text
        return Group(1, shape, self.colour(field))

    def many(self, field):
        count = self.number(2, 6)
        shape = PLURALS[self.expect(*PLURALS).text]
        return Group(count, shape, self.colour(field))


# ---------------------------------------------------------------- commands

def percent(points):
    """points of POINTS as a percentage, a half rounded upwards."""
    hundredths = (2 * 10000 * points + POINTS) // (2 * POINTS)
    return f"{hundredths // 100}.{hundredths % 100:02}%"


class Herald:
    """Holds the defined arms; every do_ method returns its output lines."""

    # command: the kinds of its fields
    COMMANDS = {"list": [], "write": ["name"],
                "draw": ["name", "number", "number"],
                "area": ["name"], "rule": ["name"],
                "compare": ["name", "name"], "nearest": ["name"],
                "closest": []}

    def __init__(self):
        self.arms = {}              # in the order of the first definitions

    def execute(self, line):
        word, *fields = line.split()
        if word == "arms":
            start = line.index("arms") + len("arms")
            parser = Parser(tokenize(line, start), self.arms)
            name, arms = parser.definition()
            self.arms[name] = arms
            return []
        if word not in self.COMMANDS:
            raise CommandError(f"unknown command {word}")
        return getattr(self, "do_" + word)(*self.parse_fields(word, fields))

    def parse_fields(self, word, fields):
        kinds = self.COMMANDS[word]
        if len(fields) != len(kinds):
            raise CommandError("wrong number of fields")
        for kind, field in zip(kinds, fields):
            if kind == "number" and not (re.fullmatch("[0-9]+", field)
                                         and 1 <= int(field) <= MAX_SIDE):
                raise CommandError(f"bad number {field}")
        for kind, field in zip(kinds, fields):
            if kind == "name" and field not in self.arms:
                raise CommandError(f"unknown arms {field}")
        return [int(field) if kind == "number" else field
                for kind, field in zip(kinds, fields)]

    def do_list(self):
        return [f"{name}: {arms.parts} parts"
                for name, arms in self.arms.items()] or ["no arms"]

    def do_write(self, name):
        return [str(self.arms[name])]

    def do_draw(self, name, width, height):
        return self.arms[name].picture(width, height)

    def do_area(self, name):
        counts = Counter(self.arms[name].standard_picture)
        shown = [t for t in TINCTURES if counts[LETTERS[t]]]
        shown.sort(key=lambda t: -counts[LETTERS[t]])
        return [", ".join(f"{t} {percent(counts[LETTERS[t]])}"
                          for t in shown)]

    def do_rule(self, name):
        return list(self.arms[name].rule_breaks()) or ["rule kept"]

    def difference(self, a, b):
        return self.arms[a].difference(self.arms[b])

    def do_compare(self, a, b):
        points = self.difference(a, b)
        return [f"{a} and {b}: {points} of {POINTS} points differ, "
                f"{percent(points)}"]

    def do_nearest(self, name):
        others = [other for other in self.arms if other != name]
        if not others:
            raise CommandError("no other arms")
        return self.do_compare(
            name, min(others, key=lambda other: self.difference(name, other)))

    def do_closest(self):
        names = list(self.arms)
        if len(names) < 2:
            raise CommandError("fewer than two arms")
        pairs = ((a, b) for i, a in enumerate(names) for b in names[i + 1:])
        return self.do_compare(
            *min(pairs, key=lambda pair: self.difference(*pair)))


def main():
    sys.setrecursionlimit(5000)
    herald = Herald()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            output = herald.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
