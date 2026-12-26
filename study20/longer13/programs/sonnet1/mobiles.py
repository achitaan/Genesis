#!/usr/bin/env python3
"""Weigh, balance and draw hanging mobiles: reads commands on stdin."""
import re
import sys
from fractions import Fraction
from math import gcd

MAX_WEIGHTS = 60
MAX_LISTED = 8
MAX_NUMBER = 9999
MAX_WIDTH = 200

TOKEN = re.compile(r"[0-9]+|[a-z]|[A-Z][A-Z0-9]*|[\[\]|:,/=]")


class CommandError(Exception):
    """An error message for the current input line."""


# ---------------------------------------------------------------- things
# Things are immutable and may be shared between definitions.

class Weight:
    count = 1

    def __init__(self, value):
        self.value = value


class Unknown:
    count = 1

    def __init__(self, letter):
        self.letter = letter


class Rod:
    def __init__(self, left, right):
        """left and right are lists of (distance, thing)."""
        self.left = tuple(left)
        self.right = tuple(right)
        self.count = sum(thing.count for _, thing in self.left + self.right)

    def arms(self):
        return self.left + self.right


def walk(thing):
    """All things inside a thing, in the order in which they are written."""
    yield thing
    if isinstance(thing, Rod):
        for _, child in thing.arms():
            yield from walk(child)


def letters_of(thing):
    return sorted({t.letter for t in walk(thing) if isinstance(t, Unknown)})


def require_known(thing):
    for part in walk(thing):
        if isinstance(part, Unknown):
            raise CommandError(f"unknown weight {part.letter}")


def total(thing):
    """Weight of a thing without unknown weights."""
    return sum(t.value for t in walk(thing) if isinstance(t, Weight))


def text_of(thing):
    if isinstance(thing, Weight):
        return str(thing.value)
    if isinstance(thing, Unknown):
        return thing.letter
    left, right = (", ".join(f"{d}: {text_of(t)}" for d, t in side)
                   for side in (thing.left, thing.right))
    return f"[{left} | {right}]"


# ---------------------------------------------------------------- parsing

def tokenize(line, start):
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
        tokens.append((pos + 1, match.group()))
        pos = match.end()
    return tokens


class Parser:
    """Recursive descent parser; errors of meaning are reported at the end."""

    def __init__(self, tokens, end_column, names):
        self.tokens = tokens
        self.index = 0
        self.end_column = end_column
        self.names = names
        self.errors = []
        self.things = []        # the things named by the command

    def peek(self):
        if self.index < len(self.tokens):
            return self.tokens[self.index][1]
        return ""

    def fail(self):
        if self.index < len(self.tokens):
            column, token = self.tokens[self.index]
            raise CommandError(f"column {column}: unexpected {token}")
        raise CommandError(
            f"column {self.end_column}: unexpected end of line")

    def take(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def expect(self, wanted):
        if self.peek() != wanted:
            self.fail()
        self.take()

    def name(self):
        if not self.peek()[:1].isupper():
            self.fail()
        return self.take()[1]

    def number(self):
        if not self.peek()[:1].isdigit():
            self.fail()
        column, token = self.take()
        value = int(token)
        if not 1 <= value <= MAX_NUMBER:
            self.errors.append(
                (column, f"number {token} is out of range"))
            return 1
        return value

    def value(self):
        result = Fraction(self.number())
        if self.peek() == "/":
            self.take()
            result /= self.number()
        return result

    def values(self):
        result = [self.value()]
        while self.peek() == ",":
            self.take()
            result.append(self.value())
        return result

    def top_thing(self):
        thing = self.thing()
        self.things.append(thing)
        return thing

    def thing(self):
        token = self.peek()
        if token[:1].isdigit():
            return Weight(self.value())
        if token[:1].islower():
            return Unknown(self.take()[1])
        if token[:1].isupper():
            column, name = self.take()
            if name not in self.names:
                self.errors.append((column, f"unknown mobile {name}"))
                return Weight(Fraction(1))
            return self.names[name]
        self.expect("[")
        left = self.arms()
        self.expect("|")
        right = self.arms()
        self.expect("]")
        return Rod(left, right)

    def arms(self):
        result = [self.arm()]
        while self.peek() == ",":
            self.take()
            result.append(self.arm())
        return result

    def arm(self):
        distance = self.value()
        self.expect(":")
        return distance, self.thing()

    def finish(self):
        if self.index < len(self.tokens):
            self.fail()
        if self.errors:
            column, message = min(self.errors)
            raise CommandError(f"column {column}: {message}")
        if any(thing.count > MAX_WEIGHTS for thing in self.things):
            raise CommandError(f"more than {MAX_WEIGHTS} weights")


# ---------------------------------------------------------- check and level

def check(thing):
    require_known(thing)
    unbalanced = []
    rods = 0

    def visit(part, path):
        """Return (weight, levels) and record unbalanced rods in order."""
        nonlocal rods
        if isinstance(part, Weight):
            return part.value, 0
        rods += 1
        slot = len(unbalanced)
        unbalanced.append(None)
        weight = Fraction(0)
        levels = 0
        moments = []
        for side, arms in (("L", part.left), ("R", part.right)):
            moment = Fraction(0)
            for number, (distance, child) in enumerate(arms, 1):
                child_weight, child_levels = visit(
                    child, path + [f"{side}{number}"])
                weight += child_weight
                moment += distance * child_weight
                levels = max(levels, child_levels)
            moments.append(moment)
        if moments[0] != moments[1]:
            unbalanced[slot] = (f"rod {' '.join(path) or 'top'}: "
                                f"left {moments[0]}, right {moments[1]}")
        return weight, levels + 1

    weight, levels = visit(thing, [])
    lines = [f"weight {weight}, {rods} rods, {levels} levels"]
    lines += [line for line in unbalanced if line] or ["balanced"]
    return lines


def level(thing):
    """The thing with every string moved to balance its rod."""
    if isinstance(thing, Weight):
        return thing
    arms = [(-d, level(child), total(child)) for d, child in thing.left]
    arms += [(d, level(child), total(child)) for d, child in thing.right]
    centre = (sum(pos * weight for pos, _, weight in arms)
              / sum(weight for _, _, weight in arms))
    # The sort is stable: left arms stay before right ones at one place.
    arms.sort(key=lambda arm: arm[0])
    return Rod([(centre - pos, child) for pos, child, _ in arms
                if pos <= centre],
               [(pos - centre, child) for pos, child, _ in arms
                if pos > centre])


# ---------------------------------------------------------- unknown weights

def equations_of(thing, letters):
    """One row per rod: coefficients of the letters, then the constant.

    Every row says that the sum of coefficient * letter + constant is 0.
    """
    index = {letter: i for i, letter in enumerate(letters)}
    size = len(letters) + 1
    rows = []

    def weight_of(part):
        vector = [Fraction(0)] * size
        if isinstance(part, Weight):
            vector[-1] = part.value
        elif isinstance(part, Unknown):
            vector[index[part.letter]] = Fraction(1)
        else:
            row = [Fraction(0)] * size
            for sign, arms in ((1, part.left), (-1, part.right)):
                for distance, child in arms:
                    for i, value in enumerate(weight_of(child)):
                        vector[i] += value
                        row[i] += sign * distance * value
            rows.append(row)
        return vector

    weight_of(thing)
    return rows


def solve(thing):
    letters = letters_of(thing)
    if not letters:
        raise CommandError("no unknown weights")
    rows = equations_of(thing, letters)
    pivots = {}          # letter index -> row index
    done = 0
    for column in range(len(letters)):
        found = next((r for r in range(done, len(rows)) if rows[r][column]),
                     None)
        if found is None:
            continue
        rows[done], rows[found] = rows[found], rows[done]
        pivot = rows[done][column]
        rows[done] = [v / pivot for v in rows[done]]
        for r, row in enumerate(rows):
            if r != done and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[done])]
        pivots[column] = done
        done += 1
    if any(row[-1] for row in rows[done:]):
        return ["no solution"]
    answers = []
    impossible = False
    for column, letter in enumerate(letters):
        row = rows[pivots[column]] if column in pivots else None
        if row is None or any(v for i, v in enumerate(row[:-1])
                              if i != column):
            answers.append(f"{letter} is free")
        else:
            value = -row[-1]
            impossible = impossible or value <= 0
            answers.append(f"{letter} = {value}")
    return [", ".join(answers) + (" (impossible)" if impossible else "")]


def arrange(values, thing):
    letters = letters_of(thing)
    if not letters:
        raise CommandError("no unknown weights")
    if len(values) < len(letters):
        raise CommandError(f"{len(letters)} unknown weights, "
                           f"but only {len(values)} weights")
    # Work with whole numbers only.
    scale = 1
    for value in values:
        scale = scale * value.denominator // gcd(scale, value.denominator)
    equations = set()
    for row in equations_of(thing, letters):
        row = row[:-1] + [row[-1] * scale]
        common = 1
        for v in row:
            common = common * v.denominator // gcd(common, v.denominator)
        equations.add(tuple(int(v * common) for v in row))
    remaining = {}       # value -> times it can still be used, in line order
    for value in values:
        remaining[value] = remaining.get(value, 0) + 1
    whole = {value: int(value * scale) for value in remaining}
    chosen = []
    ways = 0
    first = None

    def search():
        nonlocal ways, first
        if len(chosen) == len(letters):
            numbers = [whole[v] for v in chosen]
            if all(row[-1] + sum(a * b for a, b in zip(row, numbers)) == 0
                   for row in equations):
                ways += 1
                first = first or list(chosen)
            return
        for value in remaining:
            if remaining[value]:
                remaining[value] -= 1
                chosen.append(value)
                search()
                chosen.pop()
                remaining[value] += 1

    search()
    if not ways:
        return ["no way"]
    answer = ", ".join(f"{x} = {v}" for x, v in zip(letters, first))
    return [f"{ways} ways, first {answer}"]


def canonical(thing):
    """A text that is equal for two things exactly if they are alike."""
    if isinstance(thing, Weight):
        return str(thing.value)
    if isinstance(thing, Unknown):
        return thing.letter
    sides = sorted(
        ",".join(sorted(f"{d}:{canonical(t)}" for d, t in side))
        for side in (thing.left, thing.right))
    return "[" + "|".join(sides) + "]"


# ---------------------------------------------------------------- drawing

def require_whole_distances(thing):
    if not isinstance(thing, Rod):
        return
    for distance, child in thing.arms():
        if distance.denominator != 1:
            raise CommandError(f"distance {distance} is not whole")
        require_whole_distances(child)


def draw(scale, thing):
    require_known(thing)
    require_whole_distances(thing)
    lines = {}           # line number -> list of (first column, text spec)
    clashes = []

    def put(line, start, end, kind, marks=()):
        lines.setdefault(line, []).append((start, end, kind, marks))

    def layout(part, x, line):
        if isinstance(part, Weight):
            text = str(part.value)
            put(line, x, x + len(text) - 1, text)
            return
        arms = [(x - scale * int(d), child) for d, child in part.left]
        arms += [(x + scale * int(d), child) for d, child in part.right]
        columns = [column for column, _ in arms]
        if len(set(columns)) < len(columns):
            clashes.append(line)
        put(line, min(columns), max(columns), None, (x, columns))
        for column, child in arms:
            put(line + 1, column, column, "|")
            layout(child, column, line + 2)

    layout(thing, 0, 1)
    for number, items in lines.items():
        items.sort(key=lambda item: item[:2])
        if any(a[1] >= b[0] for a, b in zip(items, items[1:])):
            clashes.append(number)
    if clashes:
        raise CommandError(f"clash in line {min(clashes)}")
    left = min(item[0] for items in lines.values() for item in items)
    right = max(item[1] for items in lines.values() for item in items)
    if right - left + 1 > MAX_WIDTH:
        raise CommandError(f"wider than {MAX_WIDTH}")

    picture = []
    for number in sorted(lines):
        chars = [" "] * (right - left + 1)
        for start, end, text, marks in lines[number]:
            if text is None:
                plus, columns = marks
                chars[start - left:end - left + 1] = "-" * (end - start + 1)
                chars[plus - left] = "+"
                for column in columns:
                    chars[column - left] = "o"
            else:
                chars[start - left:end - left + 1] = text
        picture.append("".join(chars).rstrip())
    return picture


# ---------------------------------------------------------------- building

def build(length, values):
    """The mobile with the fewest levels that carries all values once."""
    memo = {}

    def best(items):
        """(levels, thing, weight) for a tuple of positions, or None."""
        if items not in memo:
            memo[items] = choose(items)
        return memo[items]

    def choose(items):
        if len(items) == 1:
            value = values[items[0]]
            return 0, Weight(value), value
        first, rest = items[0], items[1:]
        result = None
        result_key = None
        for mask in range(2 ** len(rest) - 1):
            left = (first,) + tuple(
                item for i, item in enumerate(rest) if mask >> i & 1)
            right = tuple(item for item in rest if item not in left)
            left_weight = sum(values[i] for i in left)
            right_weight = sum(values[i] for i in right)
            distance = length * right_weight / (left_weight + right_weight)
            if distance.denominator != 1:
                continue
            a, b = best(left), best(right)
            if a is None or b is None:
                continue
            levels = 1 + max(a[0], b[0])
            key = (levels, len(left), left)
            if result_key is None or key < result_key:
                result_key = key
                rod = Rod([(distance, a[1])], [(length - distance, b[1])])
                result = levels, rod, left_weight + right_weight
        return result

    found = best(tuple(range(len(values))))
    if found is None:
        return ["cannot be built"]
    return [f"{found[0]} levels: {text_of(found[1])}"]


# ---------------------------------------------------------------- driver

COMMANDS = {"define", "write", "check", "level", "solve", "alike", "draw",
            "arrange", "build"}
NUMBER_RANGES = {"draw": (1, 9), "build": (2, 60)}


def check_listed(values):
    if len(values) > MAX_LISTED:
        raise CommandError(f"more than {MAX_LISTED} weights")


def execute(line, names):
    words = list(re.finditer("[^ ]+", line))
    command = words[0].group()
    if command not in COMMANDS:
        raise CommandError(f"unknown command {command}")
    start = words[0].end()
    number = None
    if command in NUMBER_RANGES:
        if len(words) < 2:
            raise CommandError("wrong number of fields")
        field = words[1].group()
        low, high = NUMBER_RANGES[command]
        if not (re.fullmatch("[0-9]+", field) and low <= int(field) <= high):
            raise CommandError(f"bad number {field}")
        number = int(field)
        start = words[1].end()
    parser = Parser(tokenize(line, start), len(line.rstrip(" ")) + 1, names)

    if command == "define":
        name = parser.name()
        parser.expect("=")
        thing = parser.top_thing()
        parser.finish()
        names[name] = thing
        return []
    if command == "build":
        values = parser.values()
        parser.finish()
        check_listed(values)
        return build(number, values)
    if command == "arrange":
        values = parser.values()
        parser.expect("=")
        thing = parser.top_thing()
        parser.finish()
        check_listed(values)
        return arrange(values, thing)

    thing = parser.top_thing()
    if command == "alike":
        parser.expect(",")
        other = parser.top_thing()
        parser.finish()
        same = canonical(thing) == canonical(other)
        return ["alike" if same else "different"]
    parser.finish()
    if command == "write":
        return [text_of(thing)]
    if command == "check":
        return check(thing)
    if command == "level":
        require_known(thing)
        return [text_of(level(thing))]
    if command == "solve":
        return solve(thing)
    return draw(number, thing)


def main():
    names = {}
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            for output in execute(line, names):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
