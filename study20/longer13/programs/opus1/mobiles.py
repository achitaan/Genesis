"""Weigh, balance and draw mobiles that hang from the ceiling.

A THING is a Weight, an Unknown or a Rod.  Things are never changed after
they are made, so defined ones can be used in several places.
"""

import re
import sys
from fractions import Fraction

MAX_NUMBER = 9999
MAX_WEIGHTS = 60
MAX_LISTED = 8
MAX_WIDTH = 200


class CommandError(Exception):
    """An error in the input; its text is the message to print."""


# ----------------------------------------------------------------- things

class Weight:
    levels = 0
    size = 1                                # the number of weights

    def __init__(self, value):
        self.value = value

    def __str__(self):
        return str(self.value)


class Unknown:
    levels = 0
    size = 1

    def __init__(self, letter):
        self.letter = letter

    def __str__(self):
        return self.letter


class Rod:
    """A rod; the arms on both sides are tuples of (distance, thing)."""

    def __init__(self, left, right):
        self.left = tuple(left)
        self.right = tuple(right)
        self.levels = 1 + max(thing.levels for _, thing in self.arms)
        self.size = sum(thing.size for _, thing in self.arms)

    @property
    def arms(self):
        return self.left + self.right

    def __str__(self):
        sides = (", ".join("%s: %s" % arm for arm in side)
                 for side in (self.left, self.right))
        return "[%s]" % " | ".join(sides)


def leaves(thing):
    """Yield all weights and unknown weights from the left."""
    if isinstance(thing, Rod):
        for _, below in thing.arms:
            yield from leaves(below)
    else:
        yield thing


def rods(thing, path=()):
    """Yield (path, rod) for all rods in the order of their brackets."""
    if isinstance(thing, Rod):
        yield path, thing
        for side, arms in (("L", thing.left), ("R", thing.right)):
            for number, (_, below) in enumerate(arms, 1):
                yield from rods(below, path + ("%s%d" % (side, number),))


def distances(thing):
    """Yield all distances from the left, as they are written."""
    if isinstance(thing, Rod):
        for distance, below in thing.arms:
            yield distance
            yield from distances(below)


def letters_in(thing):
    """The different letters, in alphabetical order."""
    return sorted({leaf.letter for leaf in leaves(thing)
                   if isinstance(leaf, Unknown)})


def weight(thing):
    """The weight of a thing without unknown weights."""
    return sum(leaf.value for leaf in leaves(thing))


def moment(arms):
    return sum(distance * weight(thing) for distance, thing in arms)


# ----------------------------------------------------------------- tokens

TOKEN = re.compile(r"[0-9]+|[a-z]|[A-Z][A-Z0-9]*|[\[\]|:,/=]")


class Token:
    def __init__(self, text, column):
        self.text = text
        self.column = column

    @property
    def kind(self):
        """'number', 'letter', 'name', or the sign itself."""
        first = self.text[0]
        if first.isdigit():
            return "number"
        if first.isalpha():
            return "letter" if first.islower() else "name"
        return self.text


def tokenize(line, start):
    """Cut line[start:] into tokens; the line has no spaces at its end."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if not match:
            raise CommandError("column %d: unexpected character %s"
                               % (position + 1, line[position]))
        tokens.append(Token(match.group(), position + 1))
        position = match.end()
    return tokens


class Parser:
    """Parses the tokens of one line.

    Numbers out of range and unknown names do not stop the parser, as errors
    of the syntax come first; the leftmost one is kept in self.problem.
    """

    def __init__(self, line, start, names):
        self.tokens = tokenize(line, start)
        self.end_column = len(line) + 1
        self.names = names
        self.position = 0
        self.problem = None
        self.things = []                    # those named in the command

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position].kind
        return None

    def fail(self):
        if self.position < len(self.tokens):
            token = self.tokens[self.position]
            raise CommandError("column %d: unexpected %s"
                               % (token.column, token.text))
        raise CommandError("column %d: unexpected end of line"
                           % self.end_column)

    def take(self, *kinds):
        if self.peek() not in kinds:
            self.fail()
        token = self.tokens[self.position]
        self.position += 1
        return token

    def note_problem(self, token, message):
        if self.problem is None:
            self.problem = "column %d: %s" % (token.column, message)

    def number(self):
        token = self.take("number")
        value = int(token.text)
        if not 1 <= value <= MAX_NUMBER:
            self.note_problem(token, "number %s is out of range" % token.text)
            return 1                        # so that parsing can go on
        return value

    def value(self):
        numerator = self.number()
        if self.peek() != "/":
            return Fraction(numerator)
        self.take("/")
        return Fraction(numerator, self.number())

    def values(self):
        values = [self.value()]
        while self.peek() == ",":
            self.take(",")
            values.append(self.value())
        return values

    def thing(self):
        """Parse a thing that is named in the list of commands."""
        thing = self.any_thing()
        self.things.append(thing)
        return thing

    def any_thing(self):
        if self.peek() == "number":
            return Weight(self.value())
        token = self.take("letter", "name", "[")
        if token.kind == "letter":
            return Unknown(token.text)
        if token.kind == "name":
            if token.text not in self.names:
                self.note_problem(token, "unknown mobile " + token.text)
                return Unknown("?")         # so that parsing can go on
            return self.names[token.text]
        left = self.arms()
        self.take("|")
        right = self.arms()
        self.take("]")
        return Rod(left, right)

    def arms(self):
        arms = [self.arm()]
        while self.peek() == ",":
            self.take(",")
            arms.append(self.arm())
        return arms

    def arm(self):
        distance = self.value()
        self.take(":")
        return distance, self.any_thing()

    def finish(self):
        """Check the end of the line and the errors after the syntax."""
        if self.peek() is not None:
            self.fail()
        if self.problem:
            raise CommandError(self.problem)
        if any(thing.size > MAX_WEIGHTS for thing in self.things):
            raise CommandError("more than %d weights" % MAX_WEIGHTS)


# --------------------------------------------------------------- balancing

def level_thing(thing):
    """The thing with all strings moved so that every rod is balanced."""
    if not isinstance(thing, Rod):
        return thing
    places = ([(-distance, below) for distance, below in thing.left]
              + [(distance, below) for distance, below in thing.right])
    string = (sum(place * weight(below) for place, below in places)
              / weight(thing))
    places.sort(key=lambda arm: arm[0])
    return Rod([(string - place, level_thing(below))
                for place, below in places if place <= string],
               [(place - string, level_thing(below))
                for place, below in places if place > string])


def balance_equations(thing, letters):
    """One row for every rod: a factor for every letter, then a constant.

    A rod is balanced if the sum of factor times weight equals the constant.
    """
    index = {letter: i for i, letter in enumerate(letters)}
    equations = []
    for _, rod in rods(thing):
        row = [Fraction(0)] * (len(letters) + 1)
        for sign, arms in ((1, rod.left), (-1, rod.right)):
            for distance, below in arms:
                for leaf in leaves(below):
                    if isinstance(leaf, Unknown):
                        row[index[leaf.letter]] += sign * distance
                    else:
                        row[-1] -= sign * distance * leaf.value
        equations.append(row)
    return equations


def solve_equations(equations, count):
    """Return a value, or None if it is free, for each of count unknowns.

    Return None instead of the list if there is no solution.
    """
    rows = [list(row) for row in equations]
    pivots = []                             # the column of each solved row
    for column in range(count):
        done = len(pivots)
        found = next((i for i in range(done, len(rows)) if rows[i][column]),
                     None)
        if found is None:
            continue
        rows[done], rows[found] = rows[found], rows[done]
        pivot = rows[done][column]
        rows[done] = [value / pivot for value in rows[done]]
        for i, row in enumerate(rows):
            if i != done and row[column]:
                factor = row[column]
                rows[i] = [value - factor * other
                           for value, other in zip(row, rows[done])]
        pivots.append(column)
    if any(row[-1] for row in rows[len(pivots):]):
        return None
    values = [None] * count
    for row, column in zip(rows, pivots):
        if sum(1 for factor in row[:-1] if factor) == 1:
            values[column] = row[-1]
    return values


def find_arrangements(equations, count, listed):
    """Yield all different ways to choose a listed value for each unknown.

    They come in the order of the places of their values in the list.
    """
    # Every equation is checked as soon as its last unknown has a value.
    checks = [[] for _ in range(count + 1)]
    for row in equations:
        used = [i for i in range(count) if row[i]]
        checks[used[-1] + 1 if used else 0].append(
            ([(i, row[i]) for i in used], row[-1]))
    available = {}
    for value in listed:
        available[value] = available.get(value, 0) + 1
    chosen = []

    def extend():
        for factors, constant in checks[len(chosen)]:
            if sum(factor * chosen[i] for i, factor in factors) != constant:
                return
        if len(chosen) == count:
            yield tuple(chosen)
            return
        for value in available:
            if available[value]:
                available[value] -= 1
                chosen.append(value)
                yield from extend()
                chosen.pop()
                available[value] += 1

    return extend()


def shape_key(thing):
    """A value that is equal for two things exactly if they are alike."""
    if isinstance(thing, Weight):
        return ("weight", thing.value)
    if isinstance(thing, Unknown):
        return ("letter", thing.letter)
    sides = [tuple(sorted((distance, shape_key(below))
                          for distance, below in side))
             for side in (thing.left, thing.right)]
    return ("rod", tuple(sorted(sides)))


# --------------------------------------------------------------- building

class Builder:
    """Builds mobiles from weights with rods of a fixed length.

    A set of weights is an integer with one bit for each position in the list.
    """

    def __init__(self, length, values):
        self.length = length
        self.values = values
        self.weights = [sum(value for i, value in enumerate(values)
                            if group >> i & 1)
                        for group in range(1 << len(values))]
        self.known = {}

    def positions(self, group):
        return [i for i in range(len(self.values)) if group >> i & 1]

    def distances(self, left, right):
        """The distances for a balanced rod, or None if they are not whole."""
        whole = self.weights[left] + self.weights[right]
        distance = self.length * self.weights[right] / whole
        if distance.denominator != 1:
            return None
        return distance, self.length - distance

    def build(self, group):
        """The chosen mobile for a group of weights, or None."""
        if group not in self.known:
            self.known[group] = self.find(group)
        return self.known[group]

    def find(self, group):
        positions = self.positions(group)
        if len(positions) == 1:
            return Weight(self.values[positions[0]])
        first = 1 << positions[0]
        best_key = best = None
        left = group
        while left:
            left = (left - 1) & group       # the next smaller subset
            if not left & first:
                continue
            right = group ^ left
            distances = self.distances(left, right)
            if distances is None:
                continue
            things = self.build(left), self.build(right)
            if None in things:
                continue
            rod = Rod([(distances[0], things[0])], [(distances[1], things[1])])
            key = (rod.levels, left.bit_count(), self.positions(left))
            if best is None or key < best_key:
                best_key, best = key, rod
        return best


# ---------------------------------------------------------------- drawing

class Picture:
    """The pieces of a picture: (first column, last column, text) by line.

    The columns may be negative until the picture is printed.
    """

    def __init__(self, scale):
        self.scale = scale
        self.lines = []
        self.clashes = set()

    def add(self, line, column, text_length, text):
        """Add a piece; text is a function, as rods can be very long."""
        while len(self.lines) <= line:
            self.lines.append([])
        self.lines[line].append((column, column + text_length - 1, text))

    def hang(self, thing, line, column):
        if not isinstance(thing, Rod):
            text = str(thing)
            self.add(line, column, len(text), lambda: text)
            return
        ends = ([column - self.scale * int(distance)
                 for distance, _ in thing.left]
                + [column + self.scale * int(distance)
                   for distance, _ in thing.right])
        if len(set(ends)) < len(ends):
            self.clashes.add(line)
        first, last = min(ends), max(ends)

        def rod_text():
            return "".join("+" if place == column
                           else "o" if place in ends else "-"
                           for place in range(first, last + 1))
        self.add(line, first, last - first + 1, rod_text)
        for end, (_, below) in zip(ends, thing.arms):
            self.add(line + 1, end, 1, lambda: "|")
            self.hang(below, line + 2, end)

    def first_clash(self):
        """The number of the first line with a clash, or None."""
        for number, pieces in enumerate(self.lines):
            pieces.sort(key=lambda piece: piece[:2])
            overlap = any(after[0] <= before[1]
                          for before, after in zip(pieces, pieces[1:]))
            if overlap or number in self.clashes:
                return number
        return None

    def render(self):
        clash = self.first_clash()
        if clash is not None:
            raise CommandError("clash in line %d" % (clash + 1))
        start = min(pieces[0][0] for pieces in self.lines)
        end = max(pieces[-1][1] for pieces in self.lines)
        if end - start + 1 > MAX_WIDTH:
            raise CommandError("wider than %d" % MAX_WIDTH)
        result = []
        for pieces in self.lines:
            line = ""
            for first, _, text in pieces:
                line = line.ljust(first - start) + text()
            result.append(line)
        return result


# ---------------------------------------------------------------- commands
# Every command gets a parser for its tokens, and its number if it has one,
# and returns the lines to print.

def finish_known(parser):
    """Finish parsing; the only thing must not have unknown weights."""
    parser.finish()
    for leaf in leaves(parser.things[0]):
        if isinstance(leaf, Unknown):
            raise CommandError("unknown weight " + leaf.letter)


def format_solution(letters, values):
    return ", ".join("%s is free" % letter if value is None
                     else "%s = %s" % (letter, value)
                     for letter, value in zip(letters, values))


def command_define(parser):
    name = parser.take("name").text
    parser.take("=")
    thing = parser.thing()
    parser.finish()
    parser.names[name] = thing
    return []


def command_write(parser):
    thing = parser.thing()
    parser.finish()
    return [str(thing)]


def command_check(parser):
    thing = parser.thing()
    finish_known(parser)
    all_rods = list(rods(thing))
    lines = ["weight %s, %d rods, %d levels"
             % (weight(thing), len(all_rods), thing.levels)]
    for path, rod in all_rods:
        left, right = moment(rod.left), moment(rod.right)
        if left != right:
            lines.append("rod %s: left %s, right %s"
                         % (" ".join(path) or "top", left, right))
    if len(lines) == 1:
        lines.append("balanced")
    return lines


def command_level(parser):
    thing = parser.thing()
    finish_known(parser)
    return [str(level_thing(thing))]


def command_solve(parser):
    thing = parser.thing()
    parser.finish()
    letters = letters_in(thing)
    if not letters:
        raise CommandError("no unknown weights")
    values = solve_equations(balance_equations(thing, letters), len(letters))
    if values is None:
        return ["no solution"]
    line = format_solution(letters, values)
    if any(value is not None and value <= 0 for value in values):
        line += " (impossible)"
    return [line]


def command_alike(parser):
    first = parser.thing()
    parser.take(",")
    second = parser.thing()
    parser.finish()
    return ["alike" if shape_key(first) == shape_key(second) else "different"]


def command_draw(parser, scale):
    thing = parser.thing()
    finish_known(parser)
    for distance in distances(thing):
        if distance.denominator != 1:
            raise CommandError("distance %s is not whole" % distance)
    picture = Picture(scale)
    picture.hang(thing, 0, 0)
    return picture.render()


def command_arrange(parser):
    listed = parser.values()
    parser.take("=")
    thing = parser.thing()
    parser.finish()
    check_listed(listed)
    letters = letters_in(thing)
    if not letters:
        raise CommandError("no unknown weights")
    if len(letters) > len(listed):
        raise CommandError("%d unknown weights, but only %d weights"
                           % (len(letters), len(listed)))
    ways = list(find_arrangements(balance_equations(thing, letters),
                                  len(letters), listed))
    if not ways:
        return ["no way"]
    return ["%d ways, first %s"
            % (len(ways), format_solution(letters, ways[0]))]


def command_build(parser, length):
    values = parser.values()
    parser.finish()
    check_listed(values)
    mobile = Builder(length, values).build((1 << len(values)) - 1)
    if mobile is None:
        return ["cannot be built"]
    return ["%d levels: %s" % (mobile.levels, mobile)]


def check_listed(values):
    if len(values) > MAX_LISTED:
        raise CommandError("more than %d weights" % MAX_LISTED)


# word: (function, range of the number after the word or None)
COMMANDS = {
    "define": (command_define, None),
    "write": (command_write, None),
    "check": (command_check, None),
    "level": (command_level, None),
    "solve": (command_solve, None),
    "alike": (command_alike, None),
    "draw": (command_draw, (1, 9)),
    "arrange": (command_arrange, None),
    "build": (command_build, (2, 60)),
}


def execute(line, names):
    """Do one command and return the lines to print."""
    word, *fields = re.finditer("[^ ]+", line)
    if word.group() not in COMMANDS:
        raise CommandError("unknown command " + word.group())
    function, limits = COMMANDS[word.group()]
    if limits is None:
        return function(Parser(line, word.end(), names))
    if not fields:
        raise CommandError("wrong number of fields")
    text = fields[0].group()
    if (not re.fullmatch("[0-9]+", text)
            or not limits[0] <= int(text) <= limits[1]):
        raise CommandError("bad number " + text)
    return function(Parser(line, fields[0].end(), names), int(text))


def main():
    sys.setrecursionlimit(10000)
    names = {}
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            output = execute(line, names)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
