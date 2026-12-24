"""Weigh, balance, draw and build mobiles that hang from the ceiling."""

import re
import sys
from collections import namedtuple
from fractions import Fraction

MAX_NUMBER = 9999
MAX_WEIGHTS = 60
MAX_VALUES = 8
MAX_WIDTH = 200


class CommandError(Exception):
    """An error that is reported for the line at fault."""


# ---------------------------------------------------------------- things
#
# A THING is a Fraction (a weight), a letter (an unknown weight) or a Rod.

Arm = namedtuple("Arm", "distance thing")


class Rod(namedtuple("Rod", "left right")):
    """A rod with the tuples of its arms on the left and on the right."""

    __slots__ = ()

    def arms(self):
        return self.left + self.right


def leaves(thing):
    """All weights and letters, written out, from the left."""
    if isinstance(thing, Rod):
        for arm in thing.arms():
            yield from leaves(arm.thing)
    else:
        yield thing


def rods(thing, path=()):
    """All (path, rod) pairs in the order in which the rods are written."""
    if isinstance(thing, Rod):
        yield path, thing
        for side, arms in (("L", thing.left), ("R", thing.right)):
            for number, arm in enumerate(arms, 1):
                yield from rods(arm.thing, path + ("%s%d" % (side, number),))


def distances(thing):
    """All distances, written out, from the left."""
    if isinstance(thing, Rod):
        for arm in thing.arms():
            yield arm.distance
            yield from distances(arm.thing)


def letters_in(thing):
    return sorted({leaf for leaf in leaves(thing) if isinstance(leaf, str)})


def levels(thing):
    if not isinstance(thing, Rod):
        return 0
    return 1 + max(levels(arm.thing) for arm in thing.arms())


def weight(thing):
    return sum(leaves(thing), Fraction(0))


def moment(arms):
    return sum((arm.distance * weight(arm.thing) for arm in arms), Fraction(0))


def format_thing(thing):
    if not isinstance(thing, Rod):
        return str(thing)
    return "[%s | %s]" % tuple(
        ", ".join("%s: %s" % (arm.distance, format_thing(arm.thing)) for arm in arms)
        for arms in thing)


# ---------------------------------------------------------------- parsing

Token = namedtuple("Token", "kind text column")

TOKEN_PATTERN = re.compile(
    r"(?P<number>[0-9]+)|(?P<letter>[a-z])|(?P<name>[A-Z][A-Z0-9]*)"
    r"|(?P<sign>[\[\]|:,/=])")


def tokenize(line, start):
    """Cut line[start:] into tokens; the last one has the kind "end"."""
    end = len(line.rstrip(" "))
    tokens = []
    position = start
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise CommandError("column %d: unexpected character %s"
                               % (position + 1, line[position]))
        kind = match.lastgroup
        text = match.group()
        tokens.append(Token(text if kind == "sign" else kind, text, position + 1))
        position = match.end()
    tokens.append(Token("end", "", end + 1))
    return tokens


class Parser:
    """Parses values and things, with the names replaced by their things.

    Errors in the meaning only count once the whole syntax is right, so the
    first one is remembered until finish().
    """

    def __init__(self, tokens, definitions):
        self.tokens = tokens
        self.definitions = definitions
        self.index = 0
        self.problem = None

    def peek(self):
        return self.tokens[self.index].kind

    def take(self, *kinds):
        token = self.tokens[self.index]
        if token.kind not in kinds:
            what = "end of line" if token.kind == "end" else token.text
            raise CommandError("column %d: unexpected %s" % (token.column, what))
        self.index += 1
        return token

    def note(self, token, message):
        if self.problem is None:
            self.problem = "column %d: %s" % (token.column, message)

    def finish(self, things=()):
        self.take("end")
        if self.problem:
            raise CommandError(self.problem)
        for thing in things:
            if sum(1 for _ in leaves(thing)) > MAX_WEIGHTS:
                raise CommandError("more than %d weights" % MAX_WEIGHTS)

    def number(self):
        token = self.take("number")
        number = int(token.text)
        if not 1 <= number <= MAX_NUMBER:
            self.note(token, "number %s is out of range" % token.text)
            return 1
        return number

    def value(self):
        numerator = self.number()
        if self.peek() != "/":
            return Fraction(numerator)
        self.take("/")
        return Fraction(numerator, self.number())

    def list_of(self, parse):
        found = [parse()]
        while self.peek() == ",":
            self.take(",")
            found.append(parse())
        return found

    def values(self):
        return self.list_of(self.value)

    def thing(self):
        if self.peek() == "number":
            return self.value()
        token = self.take("letter", "name", "[")
        if token.kind == "letter":
            return token.text
        if token.kind == "name":
            if token.text not in self.definitions:
                self.note(token, "unknown mobile %s" % token.text)
            return self.definitions.get(token.text, Fraction(1))
        left = self.list_of(self.arm)
        self.take("|")
        right = self.list_of(self.arm)
        self.take("]")
        return Rod(tuple(left), tuple(right))

    def arm(self):
        distance = self.value()
        self.take(":")
        return Arm(distance, self.thing())


# ---------------------------------------------------------------- equations

def linear_form(thing):
    """The weight of a thing as {letter: factor}, with "" for the constant."""
    form = {}
    for leaf in leaves(thing):
        if isinstance(leaf, str):
            form[leaf] = form.get(leaf, 0) + 1
        else:
            form[""] = form.get("", 0) + leaf
    return form


def balance_equations(thing):
    """For every rod its left moment minus its right one, as a linear form."""
    equations = []
    for _, rod in rods(thing):
        equation = {}
        for sign, arms in ((1, rod.left), (-1, rod.right)):
            for arm in arms:
                for letter, factor in linear_form(arm.thing).items():
                    equation[letter] = (equation.get(letter, Fraction(0))
                                        + sign * arm.distance * factor)
        equations.append(equation)
    return equations


def solve_equations(equations, letters):
    """The letters that have only one value, with it, as a dictionary; None
    if there is no solution."""
    columns = letters + [""]
    rows = [[equation.get(name, Fraction(0)) for name in columns]
            for equation in equations]
    pivots = []
    for column in range(len(letters)):
        done = len(pivots)
        found = next((r for r in range(done, len(rows)) if rows[r][column]), None)
        if found is None:
            continue
        rows[done], rows[found] = rows[found], rows[done]
        pivot = rows[done][column]
        rows[done] = [value / pivot for value in rows[done]]
        for r, row in enumerate(rows):
            if r != done and row[column]:
                factor = row[column]
                rows[r] = [x - factor * y for x, y in zip(row, rows[done])]
        pivots.append(column)
    if any(row[-1] for row in rows[len(pivots):]):
        return None
    return {letters[column]: -row[-1] for column, row in zip(pivots, rows)
            if sum(1 for factor in row[:-1] if factor) == 1}


# ---------------------------------------------------------------- commands
#
# Every command gets its parsed arguments and returns the lines to print.

def require_known(thing):
    for leaf in leaves(thing):
        if isinstance(leaf, str):
            raise CommandError("unknown weight %s" % leaf)


def require_letters(thing):
    letters = letters_in(thing)
    if not letters:
        raise CommandError("no unknown weights")
    return letters


def do_write(thing):
    return [format_thing(thing)]


def do_check(thing):
    require_known(thing)
    all_rods = list(rods(thing))
    lines = ["weight %s, %d rods, %d levels"
             % (weight(thing), len(all_rods), levels(thing))]
    for path, rod in all_rods:
        left, right = moment(rod.left), moment(rod.right)
        if left != right:
            lines.append("rod %s: left %s, right %s"
                         % (" ".join(path) or "top", left, right))
    if len(lines) == 1:
        lines.append("balanced")
    return lines


def levelled(thing):
    """The thing with the strings of all rods moved to where they balance."""
    if not isinstance(thing, Rod):
        return thing
    string = (moment(thing.right) - moment(thing.left)) / weight(thing)
    places = ([(-arm.distance, arm.thing) for arm in thing.left]
              + [(arm.distance, arm.thing) for arm in thing.right])
    places.sort(key=lambda place: place[0])
    arms = [(place - string, levelled(below)) for place, below in places]
    return Rod(tuple(Arm(-place, below) for place, below in arms if place <= 0),
               tuple(Arm(place, below) for place, below in arms if place > 0))


def do_level(thing):
    require_known(thing)
    return [format_thing(levelled(thing))]


def do_solve(thing):
    letters = require_letters(thing)
    values = solve_equations(balance_equations(thing), letters)
    if values is None:
        return ["no solution"]
    line = ", ".join("%s = %s" % (letter, values[letter]) if letter in values
                     else "%s is free" % letter for letter in letters)
    if any(value <= 0 for value in values.values()):
        line += " (impossible)"
    return [line]


def pattern_of(thing):
    """A text that is equal for things that are alike, and only for them."""
    if not isinstance(thing, Rod):
        return str(thing)
    sides = [",".join(sorted("%s:%s" % (arm.distance, pattern_of(arm.thing))
                             for arm in arms)) for arms in thing]
    return "[%s|%s]" % tuple(sorted(sides))


def do_alike(first, second):
    return ["alike" if pattern_of(first) == pattern_of(second) else "different"]


Piece = namedtuple("Piece", "start text")  # characters that stand side by side


def rod_piece(column, left, right):
    """The line of a rod; left and right are the columns of its arms."""
    start, end = min(left), max(right)
    line = ["-"] * (end - start + 1)
    for arm in left + right:
        line[arm - start] = "o"
    line[column - start] = "+"
    return Piece(start, "".join(line))


def lay_out(thing, scale):
    """The lines of the picture, each a list of pieces, and the set of the
    lines in which arms of one rod clash."""
    lines = []
    clashes = set()

    def put(number, piece):
        while len(lines) <= number:
            lines.append([])
        lines[number].append(piece)

    def place(part, number, column):
        if not isinstance(part, Rod):
            put(number, Piece(column, str(part)))
            return
        left = [column - scale * int(arm.distance) for arm in part.left]
        right = [column + scale * int(arm.distance) for arm in part.right]
        if len(set(left + right)) < len(left + right):
            clashes.add(number)
        put(number, rod_piece(column, left, right))
        for arm_column, arm in zip(left + right, part.arms()):
            put(number + 1, Piece(arm_column, "|"))
            place(arm.thing, number + 2, arm_column)

    place(thing, 0, 0)
    return lines, clashes


def do_draw(scale, thing):
    require_known(thing)
    for distance in distances(thing):
        if distance.denominator != 1:
            raise CommandError("distance %s is not whole" % distance)
    lines, clashes = lay_out(thing, scale)
    for number, pieces in enumerate(lines):
        pieces.sort()
        if number in clashes or any(
                a.start + len(a.text) > b.start for a, b in zip(pieces, pieces[1:])):
            raise CommandError("clash in line %d" % (number + 1))
    first = min(pieces[0].start for pieces in lines)
    last = max(pieces[-1].start + len(pieces[-1].text) for pieces in lines)
    if last - first > MAX_WIDTH:
        raise CommandError("wider than %d" % MAX_WIDTH)
    picture = []
    for pieces in lines:
        text = ""
        for piece in pieces:
            text = text.ljust(piece.start - first) + piece.text
        picture.append(text)
    return picture


def do_arrange(values, thing):
    if len(values) > MAX_VALUES:
        raise CommandError("more than %d weights" % MAX_VALUES)
    letters = require_letters(thing)
    if len(values) < len(letters):
        raise CommandError("%d unknown weights, but only %d weights"
                           % (len(letters), len(values)))
    # Every equation is tested as soon as its last letter has a value.
    tests = [[] for _ in range(len(letters) + 1)]
    for equation in balance_equations(thing):
        known = [n for n, letter in enumerate(letters, 1) if equation.get(letter)]
        tests[max(known, default=0)].append(equation)
    left_over = {}  # keeps the order in which the values are listed
    for value in values:
        left_over[value] = left_over.get(value, 0) + 1
    chosen = {"": Fraction(1)}
    count = 0
    first = None

    def choose(index):
        nonlocal count, first
        for equation in tests[index]:
            if sum(factor * chosen[name] for name, factor in equation.items()
                   if factor):
                return
        if index == len(letters):
            count += 1
            first = first or dict(chosen)
            return
        for value in left_over:
            if left_over[value]:
                left_over[value] -= 1
                chosen[letters[index]] = value
                choose(index + 1)
                left_over[value] += 1

    choose(0)
    if not count:
        return ["no way"]
    return ["%d ways, first %s" % (count, ", ".join(
        "%s = %s" % (letter, first[letter]) for letter in letters))]


class Builder:
    """Builds balanced mobiles with two arms on every rod. A set of weights
    is given by the rising tuple of their positions in the list."""

    def __init__(self, length, values):
        self.length = length
        self.values = values
        self.known = {}

    def build(self, chosen):
        """The (levels, thing) that is wanted, or None if there is none."""
        if chosen not in self.known:
            self.known[chosen] = self.search(chosen)
        return self.known[chosen]

    def search(self, chosen):
        if len(chosen) == 1:
            return 0, self.values[chosen[0]]
        total = self.sum_of(chosen)
        best = None
        for left in self.left_sides(chosen):
            right = tuple(p for p in chosen if p not in left)
            distance = self.length * self.sum_of(right) / total
            if distance.denominator != 1:
                continue
            on_left, on_right = self.build(left), self.build(right)
            if on_left is None or on_right is None:
                continue
            height = 1 + max(on_left[0], on_right[0])
            if best is None or height < best[0]:
                best = height, Rod((Arm(distance, on_left[1]),),
                                   (Arm(self.length - distance, on_right[1]),))
        return best

    def sum_of(self, chosen):
        return sum(self.values[position] for position in chosen)

    @staticmethod
    def left_sides(chosen):
        """All possible left sides, the preferred ones first."""
        first, others = chosen[0], chosen[1:]
        sides = [(first,) + tuple(p for bit, p in enumerate(others) if mask >> bit & 1)
                 for mask in range(2 ** len(others) - 1)]
        return sorted(sides, key=lambda side: (len(side), side))


def do_build(length, values):
    if len(values) > MAX_VALUES:
        raise CommandError("more than %d weights" % MAX_VALUES)
    result = Builder(length, values).build(tuple(range(len(values))))
    if result is None:
        return ["cannot be built"]
    return ["%d levels: %s" % (result[0], format_thing(result[1]))]


# ---------------------------------------------------------------- lines

THING_COMMANDS = {
    "write": do_write,
    "check": do_check,
    "level": do_level,
    "solve": do_solve,
}

# The commands with a number before the tokens, and its range.
NUMBER_COMMANDS = {
    "draw": (1, 9),
    "build": (2, 60),
}

WORDS = {"define", "alike", "arrange", *THING_COMMANDS, *NUMBER_COMMANDS}


def read_number(line, start, limits):
    """The number after the command word and the position after it."""
    field = re.compile(" *([^ ]+)").match(line, start)
    if not field:
        raise CommandError("wrong number of fields")
    text = field.group(1)
    low, high = limits
    if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
        raise CommandError("bad number %s" % text)
    return int(text), field.end()


def execute(line, definitions):
    """Run the command in the line and return the lines to print."""
    match = re.match(" *([^ ]+)", line)
    word, start = match.group(1), match.end()
    if word not in WORDS:
        raise CommandError("unknown command %s" % word)
    number = None
    if word in NUMBER_COMMANDS:
        number, start = read_number(line, start, NUMBER_COMMANDS[word])
    parser = Parser(tokenize(line, start), definitions)

    if word == "define":
        name = parser.take("name").text
        parser.take("=")
        thing = parser.thing()
        parser.finish([thing])
        definitions[name] = thing
        return []
    if word == "build":
        values = parser.values()
        parser.finish()
        return do_build(number, values)
    if word == "arrange":
        values = parser.values()
        parser.take("=")
        thing = parser.thing()
        parser.finish([thing])
        return do_arrange(values, thing)
    if word == "alike":
        first = parser.thing()
        parser.take(",")
        second = parser.thing()
        parser.finish([first, second])
        return do_alike(first, second)
    thing = parser.thing()
    parser.finish([thing])
    if word == "draw":
        return do_draw(number, thing)
    return THING_COMMANDS[word](thing)


def main():
    sys.setrecursionlimit(10000)
    definitions = {}
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = execute(line, definitions)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
