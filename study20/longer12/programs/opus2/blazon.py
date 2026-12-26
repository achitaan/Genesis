"""Read descriptions of coats of arms, draw them and compare them.

Commands are read from stdin, one per line; results go to stdout.

All geometry is exact.  A point is given by whole numbers x, y and unit, and
stands for the point x / unit, y / unit of the arms.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from operator import ne
from typing import Optional

TINCTURES = {"or": "O", "argent": "A", "gules": "G", "azure": "B",
             "sable": "S", "vert": "V", "purpure": "P", "ermine": "E"}
METALS = {"or", "argent"}
COLOURS = {"gules", "azure", "sable", "vert", "purpure"}
COUNTERCHANGED = "counterchanged"

MAX_PARTS = 16
MAX_DRAWING = 80
SAMPLE = 60                     # width and height of the compared pictures
SAMPLE_POINTS = SAMPLE * SAMPLE


class CommandError(Exception):
    """A mistake in one input line; the text is the message to print."""


# ---------------------------------------------------------------- geometry

# Where a field that is divided in two has its first tincture.
DIVISIONS = {
    "per pale": lambda x, y, unit: 2 * x < unit,
    "per fess": lambda x, y, unit: 2 * y < unit,
    "per bend": lambda x, y, unit: y < x,
    "per bend sinister": lambda x, y, unit: x + y < unit,
    "per chevron": lambda x, y, unit: 2 * y - unit < abs(2 * x - unit),
    "per saltire": lambda x, y, unit: abs(2 * y - unit) > abs(2 * x - unit),
    "quarterly": lambda x, y, unit: (2 * x < unit) == (2 * y < unit),
}

# The same for stripes; n is their number.
STRIPES = {
    "paly": lambda x, y, unit, n: n * x // unit % 2 == 0,
    "barry": lambda x, y, unit, n: n * y // unit % 2 == 0,
    "bendy": lambda x, y, unit, n: n * (y + unit - x) // (2 * unit) % 2 == 0,
    "chequy": lambda x, y, unit, n: (n * x // unit + n * y // unit) % 2 == 0,
}

# The points that an ordinary covers.
ORDINARIES = {
    "chief": lambda x, y, unit: 3 * y < unit,
    "base": lambda x, y, unit: 3 * y >= 2 * unit,
    "pale": lambda x, y, unit: unit <= 3 * x < 2 * unit,
    "fess": lambda x, y, unit: unit <= 3 * y < 2 * unit,
    "bend": lambda x, y, unit: 5 * abs(x - y) < unit,
    "bend sinister": lambda x, y, unit: 5 * abs(x + y - unit) < unit,
    "cross": lambda x, y, unit: (4 * abs(2 * x - unit) < unit
                                 or 4 * abs(2 * y - unit) < unit),
    "saltire": lambda x, y, unit: (8 * abs(x - y) < unit
                                   or 8 * abs(x + y - unit) < unit),
    "chevron": lambda x, y, unit: (
        0 <= 4 * y - unit - 2 * abs(2 * x - unit) < unit),
    "bordure": lambda x, y, unit: 10 * min(x, y, unit - x, unit - y) < unit,
    "canton": lambda x, y, unit: 3 * x < unit and 3 * y < unit,
    "pile": lambda x, y, unit: 3 * abs(2 * x - unit) < 2 * (unit - y),
}
CHARGEABLE = {"chief", "base", "pale", "fess", "bend", "bend sinister"}
TWO_SIDED = {"fess", "chevron", "pale"}

# The points that a shape covers; u and v are the distances from its centre
# and one is its size, all in the same unit.
SHAPES = {
    "roundel": lambda u, v, one: u * u + v * v <= one * one,
    "annulet": lambda u, v, one: one * one <= 4 * (u * u + v * v)
                                 <= 4 * one * one,
    "lozenge": lambda u, v, one: u + v <= one,
    "mascle": lambda u, v, one: one <= 2 * (u + v) <= 2 * one,
    "billet": lambda u, v, one: 2 * u <= one and v <= one,
    "crosslet": lambda u, v, one: (u <= one and v <= one
                                   and 3 * min(u, v) <= one),
}
PLURALS = {shape + "s": shape for shape in SHAPES}

# The centres of shapes are given in this fraction of the arms, which makes
# all of them whole numbers.
GRID = 120


def on_grid(numerator, denominator):
    assert numerator * GRID % denominator == 0
    return numerator * GRID // denominator


# Groups that stand alone on the field: (one over the size, centres in 1/8).
FREE_GROUPS = {
    1: (4, [(4, 4)]),
    2: (5, [(2, 4), (6, 4)]),
    3: (6, [(2, 2), (6, 2), (4, 6)]),
    4: (6, [(2, 2), (6, 2), (2, 6), (6, 6)]),
    5: (8, [(2, 2), (6, 2), (4, 4), (2, 6), (6, 6)]),
    6: (10, [(2, 2), (4, 2), (6, 2), (3, 4), (5, 4), (4, 6)]),
}

MIDDLE = on_grid(1, 2)
FIRST_THIRD = on_grid(1, 6)     # the middle of the first third
LAST_THIRD = on_grid(5, 6)

# The centre for a position t along a row of shapes.
ROWS = {
    "chief": lambda t: (t, FIRST_THIRD),
    "fess": lambda t: (t, MIDDLE),
    "base": lambda t: (t, LAST_THIRD),
    "pale": lambda t: (MIDDLE, t),
    "bend": lambda t: (t, t),
    "bend sinister": lambda t: (GRID - t, t),
    "left": lambda t: (FIRST_THIRD, t),
    "right": lambda t: (LAST_THIRD, t),
}


def row_of_shapes(row, count):
    return [ROWS[row](on_grid(2 * i - 1, 2 * count))
            for i in range(1, count + 1)]


# ---------------------------------------------------------------- arms

@dataclass
class Field:
    """A field; kind is "", a division or the name of stripes."""
    kind: str
    tinctures: tuple            # one or two
    number: Optional[int] = None

    def is_plain(self):
        return len(self.tinctures) == 1

    def tinctures_at(self, x, y, unit):
        """The tincture at a point and the other one of the field."""
        if self.is_plain():
            return self.tinctures * 2
        if self.number is None:
            is_first = DIVISIONS[self.kind](x, y, unit)
        else:
            is_first = STRIPES[self.kind](x, y, unit, self.number)
        return self.tinctures if is_first else self.tinctures[::-1]

    def __str__(self):
        text = " and ".join(self.tinctures)
        if self.number is not None:
            return f"{self.kind} of {self.number} {text}"
        return f"{self.kind} {text}".lstrip()


@dataclass
class Group:
    """One or more equal shapes."""
    shape: str
    count: int
    colour: str
    scale: int = 0                                  # one over the size
    centres: list = field(default_factory=list)     # in 1/GRID

    def place_freely(self):
        self.scale, centres = FREE_GROUPS[self.count]
        self.centres = [(on_grid(x, 8), on_grid(y, 8)) for x, y in centres]

    def place_in(self, row):
        self.scale = 2 * self.count + 6
        self.centres = row_of_shapes(row, self.count)

    def place_around(self, ordinary):
        rows = ("left", "right") if ordinary == "pale" else ("chief", "base")
        second = self.count // 2
        self.scale = 2 * self.count + 6
        self.centres = (row_of_shapes(rows[0], self.count - second)
                        + row_of_shapes(rows[1], second))

    def covers(self, x, y, unit):
        covers = SHAPES[self.shape]
        one = GRID * unit
        return any(covers(abs(GRID * x - centre_x * unit) * self.scale,
                          abs(GRID * y - centre_y * unit) * self.scale, one)
                   for centre_x, centre_y in self.centres)

    def __str__(self):
        if self.count == 1:
            return f"a {self.shape} {self.colour}"
        return f"{self.count} {self.shape}s {self.colour}"


@dataclass
class Ordinary:
    name: str
    colour: str

    def covers(self, x, y, unit):
        return ORDINARIES[self.name](x, y, unit)

    def __str__(self):
        return f"a {self.name} {self.colour}"


@dataclass
class OrdinaryCharge:
    ordinary: Ordinary
    charged_with: Optional[Group] = None
    between: Optional[Group] = None

    def layers(self):
        """The things to draw, in their order."""
        things = (self.ordinary, self.charged_with, self.between)
        return [thing for thing in things if thing]

    def laid_on(self):
        """Yield (thing, thing it lies on or None for the field)."""
        yield self.ordinary, None
        if self.charged_with:
            yield self.charged_with, self.ordinary
        if self.between:
            yield self.between, None

    def __str__(self):
        text = str(self.ordinary)
        if self.charged_with:
            text += f" charged with {self.charged_with}"
        if self.between:
            text += f" between {self.between}"
        return text


@dataclass
class GroupCharge:
    group: Group
    where: Optional[str] = None

    def layers(self):
        return [self.group]

    def laid_on(self):
        yield self.group, None

    def __str__(self):
        return f"{self.group} in {self.where}" if self.where \
            else str(self.group)


class SimpleArms:
    """A field with charges."""

    parts = 1

    def __init__(self, field_, charges):
        self.field = field_
        self.charges = charges
        self.top_down = [thing for charge in charges
                         for thing in charge.layers()][::-1]

    def tincture_at(self, x, y, unit):
        here, other = self.field.tinctures_at(x, y, unit)
        for thing in self.top_down:
            if thing.covers(x, y, unit):
                return other if thing.colour == COUNTERCHANGED \
                    else thing.colour
        return here

    def rule_breaks(self):
        """Yield a text for everything that breaks the rule of tincture."""
        for charge in self.charges:
            for thing, below in charge.laid_on():
                grounds = (below.colour,) if below else self.field.tinctures
                if any({thing.colour, *grounds} <= kind
                       for kind in (METALS, COLOURS)):
                    yield f"{thing} on {below or 'the field'}"

    def __str__(self):
        return ", ".join(map(str, [self.field, *self.charges]))


class DividedArms:
    """Arms put together from two (impale) or four (quarter) others."""

    PART_COUNTS = {"impale": 2, "quarter": 4}

    def __init__(self, kind, members):
        self.kind = kind
        self.members = members
        self.parts = sum(member.parts for member in members)

    def tincture_at(self, x, y, unit):
        index = 0
        x *= 2
        if x >= unit:
            x -= unit
            index += 1
        if self.kind == "quarter":
            y *= 2
            if y >= unit:
                y -= unit
                index += 2
        return self.members[index].tincture_at(x, y, unit)

    def rule_breaks(self):
        for member in self.members:
            yield from member.rule_breaks()

    def __str__(self):
        return " ".join([self.kind, *(f"( {m} )" for m in self.members)])


def picture(arms, width, height):
    """The rows of a picture, as strings of letters."""
    unit = 4 * width * height       # makes both coordinates whole numbers
    return ["".join(TINCTURES[arms.tincture_at((2 * c - 1) * 2 * height,
                                               (2 * r - 1) * 2 * width, unit)]
                    for c in range(1, width + 1))
            for r in range(1, height + 1)]


# ---------------------------------------------------------------- parsing

TOKEN = re.compile(r"(?P<name>[A-Z][A-Za-z]*)|(?P<word>[a-z]+)"
                   r"|(?P<number>[0-9]+)|(?P<sign>[(),=])")


@dataclass
class Token:
    kind: str       # name, word, number, sign or end
    text: str
    column: int


def tokenize(line, start):
    """Cut line[start:] into tokens, ending with one of the kind 'end'."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if not match:
            raise CommandError(f"column {position + 1}: unexpected character "
                               f"{line[position]}")
        tokens.append(Token(match.lastgroup, match.group(), position + 1))
        position = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


class Parser:
    """Recursive descent parser for the line that defines arms.

    Syntax errors are raised at once.  Other errors are collected, because
    they only count if the syntax of the whole line is right.
    """

    def __init__(self, tokens, known):
        self.tokens = tokens
        self.known = known      # name: arms
        self.next = 0
        self.errors = []        # (column, message)

    # -- tokens

    @property
    def token(self):
        return self.tokens[self.next]

    def fail(self):
        what = "end of line" if self.token.kind == "end" else self.token.text
        raise CommandError(f"column {self.token.column}: unexpected {what}")

    def take_kind(self, kind):
        if self.token.kind != kind:
            self.fail()
        self.next += 1
        return self.tokens[self.next - 1]

    def take(self, *texts):
        """Take a token that is one of the texts."""
        if self.token.text not in texts or self.token.kind == "end":
            self.fail()
        self.next += 1
        return self.tokens[self.next - 1]

    def accept(self, text):
        """Take the token if it is this text; return it or None."""
        return self.take(text) if self.token.text == text else None

    def note(self, token, message):
        self.errors.append((token.column, message))

    def number(self, low, high):
        """Take a number; one that is out of range is noted as an error and
        replaced, so that the rest of the line can be read."""
        token = self.take_kind("number")
        value = int(token.text)
        if not low <= value <= high:
            self.note(token, f"{token.text} is out of range")
            return low
        return value

    # -- the language

    def definition(self):
        name = self.take_kind("name").text
        self.take("=")
        arms = self.arms()
        self.take_kind("end")
        if self.errors:
            column, message = min(self.errors)
            raise CommandError(f"column {column}: {message}")
        if arms.parts > MAX_PARTS:
            raise CommandError(f"more than {MAX_PARTS} parts")
        return name, arms

    def arms(self):
        if self.token.text in DividedArms.PART_COUNTS:
            kind = self.take_kind("word").text
            count = DividedArms.PART_COUNTS[kind]
            return DividedArms(kind, [self.part() for _ in range(count)])
        field_ = self.field()
        charges = []
        while self.accept(","):
            charges.append(self.charge(field_))
        return SimpleArms(field_, charges)

    def part(self):
        if self.accept("("):
            arms = self.arms()
            self.take(")")
            return arms
        token = self.take_kind("name")
        if token.text not in self.known:
            self.note(token, f"unknown arms {token.text}")
            return SimpleArms(Field("", ("or",)), [])   # never used
        return self.known[token.text]

    def field(self):
        if self.token.text in TINCTURES:
            return Field("", (self.take(*TINCTURES).text,))
        kind = self.take("per", "quarterly", *STRIPES).text
        number = None
        if kind == "per":
            line = self.take("pale", "fess", "bend", "chevron", "saltire").text
            kind += " " + self.with_sinister(line)
        elif kind in STRIPES:
            self.take("of")
            number = self.number(2, 20)
        first = self.take(*TINCTURES).text
        self.take("and")
        return Field(kind, (first, self.take(*TINCTURES).text), number)

    def with_sinister(self, word):
        if word == "bend" and self.accept("sinister"):
            return "bend sinister"
        return word

    def colour(self, field_):
        token = self.take(COUNTERCHANGED, *TINCTURES)
        if token.text == COUNTERCHANGED and field_.is_plain():
            self.note(token, "nothing to counterchange")
        return token.text

    def charge(self, field_):
        if self.token.kind == "number":
            return self.group_charge(self.many(field_))
        self.take("a")
        if self.token.text in SHAPES:
            return self.group_charge(self.one_shape(field_))
        name = self.with_sinister(self.take(*ORDINARIES, *SHAPES).text)
        charge = OrdinaryCharge(Ordinary(name, self.colour(field_)))

        token = self.accept("charged")
        if token:
            self.take("with")
            charge.charged_with = self.group(field_)
            if name in CHARGEABLE:
                charge.charged_with.place_in(name)
            else:
                self.note(token, f"a {name} cannot be charged")

        token = self.accept("between")
        if token:
            charge.between = self.many(field_)
            if name not in TWO_SIDED:
                self.note(token, f"nothing goes on both sides of a {name}")
            else:
                charge.between.place_around(name)
        return charge

    def group_charge(self, group):
        """The rest of a charge that begins with this group."""
        if self.accept("in"):
            where = self.take("chief", "fess", "base", "pale").text
            group.place_in(where)
            return GroupCharge(group, where)
        group.place_freely()
        return GroupCharge(group)

    def group(self, field_):
        if self.token.kind == "number":
            return self.many(field_)
        self.take("a")
        return self.one_shape(field_)

    def one_shape(self, field_):
        shape = self.take(*SHAPES).text
        return Group(shape, 1, self.colour(field_))

    def many(self, field_):
        count = self.number(2, 6)
        shape = PLURALS[self.take(*PLURALS).text]
        return Group(shape, count, self.colour(field_))


# ---------------------------------------------------------------- commands

def percent(points):
    """A number of points of the sample as a percentage, rounded half up."""
    hundredths = (2 * points * 10000 + SAMPLE_POINTS) // (2 * SAMPLE_POINTS)
    return f"{hundredths // 100}.{hundredths % 100:02d}%"


def parse_number(text, low, high):
    if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
        raise CommandError(f"bad number {text}")
    return int(text)


class Herald:
    """Carries out commands and remembers the defined arms."""

    # command: (number of names, number of other fields)
    COMMANDS = {"list": (0, 0), "write": (1, 0), "draw": (1, 2),
                "area": (1, 0), "rule": (1, 0), "compare": (2, 0),
                "nearest": (1, 0), "closest": (0, 0)}

    def __init__(self):
        self.arms = {}          # name: arms, in the order of definition
        self.samples = {}       # name: picture for comparing, if made

    def run(self, line):
        """Carry out one line and return the lines to print."""
        command, *fields = line.split()
        if command == "arms":
            return self.define(line)
        if command not in self.COMMANDS:
            raise CommandError(f"unknown command {command}")
        name_count, number_count = self.COMMANDS[command]
        if len(fields) != name_count + number_count:
            raise CommandError("wrong number of fields")
        names = fields[:name_count]
        numbers = [parse_number(text, 1, MAX_DRAWING)
                   for text in fields[name_count:]]
        for name in names:
            if name not in self.arms:
                raise CommandError(f"unknown arms {name}")
        return getattr(self, "do_" + command)(*names, *numbers)

    def define(self, line):
        start = line.index("arms") + len("arms")
        name, arms = Parser(tokenize(line, start), self.arms).definition()
        self.arms[name] = arms
        self.samples.pop(name, None)
        return []

    def sample(self, name):
        if name not in self.samples:
            self.samples[name] = "".join(
                picture(self.arms[name], SAMPLE, SAMPLE))
        return self.samples[name]

    def difference(self, one, other):
        return sum(map(ne, self.sample(one), self.sample(other)))

    def do_list(self):
        return [f"{name}: {arms.parts} parts"
                for name, arms in self.arms.items()] or ["no arms"]

    def do_write(self, name):
        return [str(self.arms[name])]

    def do_draw(self, name, width, height):
        return picture(self.arms[name], width, height)

    def do_area(self, name):
        counts = Counter(self.sample(name))
        present = [(tincture, counts[letter])
                   for tincture, letter in TINCTURES.items() if counts[letter]]
        present.sort(key=lambda entry: -entry[1])
        return [", ".join(f"{tincture} {percent(count)}"
                          for tincture, count in present)]

    def do_rule(self, name):
        return list(self.arms[name].rule_breaks()) or ["rule kept"]

    def do_compare(self, one, other):
        count = self.difference(one, other)
        return [f"{one} and {other}: {count} of {SAMPLE_POINTS} points "
                f"differ, {percent(count)}"]

    def do_nearest(self, name):
        others = [other for other in self.arms if other != name]
        if not others:
            raise CommandError("no other arms")
        return self.do_compare(name, min(
            others, key=lambda other: self.difference(name, other)))

    def do_closest(self):
        if len(self.arms) < 2:
            raise CommandError("fewer than two arms")
        return self.do_compare(*min(
            combinations(self.arms, 2),
            key=lambda pair: self.difference(*pair)))


def main():
    herald = Herald()
    for number, line in enumerate(sys.stdin, 1):
        line = line.rstrip(" \r\n")
        if not line or line.lstrip(" ").startswith("#"):
            continue
        try:
            output = herald.run(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
