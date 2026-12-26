"""Weigh, balance and draw mobiles, driven by commands on stdin."""
import re
import sys
from fractions import Fraction
from itertools import combinations

MAX_WEIGHTS = 60
MAX_VALUES = 8
MAX_PICTURE_WIDTH = 200


class MobileError(Exception):
    """An error message to be printed for the current line."""


# ---------------------------------------------------------------- model

class Weight:
    def __init__(self, value):
        self.value = value
        self.count = 1


class Unknown:
    def __init__(self, letter):
        self.letter = letter
        self.count = 1


class Rod:
    """left and right are lists of arms (distance, thing)."""

    def __init__(self, left, right):
        self.left = left
        self.right = right
        self.count = sum(thing.count for _, thing in left + right)

    def arms(self):
        return self.left + self.right


def format_thing(thing):
    if isinstance(thing, Weight):
        return str(thing.value)
    if isinstance(thing, Unknown):
        return thing.letter
    sides = [", ".join(f"{d}: {format_thing(t)}" for d, t in side)
             for side in (thing.left, thing.right)]
    return "[" + " | ".join(sides) + "]"


def letters_in(thing):
    """All unknown letters in written order, with repetitions."""
    if isinstance(thing, Unknown):
        yield thing.letter
    elif isinstance(thing, Rod):
        for _, child in thing.arms():
            yield from letters_in(child)


def rods(thing, path=()):
    """All rods with their paths, in the order of their brackets."""
    if isinstance(thing, Rod):
        yield path, thing
        for side, arms in (("L", thing.left), ("R", thing.right)):
            for number, (_, child) in enumerate(arms, 1):
                yield from rods(child, path + (f"{side}{number}",))


def total_weight(thing):
    if isinstance(thing, Weight):
        return thing.value
    return sum(total_weight(child) for _, child in thing.arms())


def levels(thing):
    if isinstance(thing, Rod):
        return 1 + max(levels(child) for _, child in thing.arms())
    return 0


# ---------------------------------------------------------------- tokens and syntax

TOKEN_RE = re.compile(r"[0-9]+|[a-z]|[A-Z][A-Z0-9]*|[\[\]|:,/=]")


class Token:
    def __init__(self, text, column):
        self.text = text
        self.column = column


def tokenize(line, start):
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN_RE.match(line, pos)
        if not match:
            raise MobileError(f"column {pos + 1}: unexpected character {line[pos]}")
        tokens.append(Token(match.group(), pos + 1))
        pos = match.end()
    return tokens


class Parser:
    """Builds a syntax tree; values are kept as tokens until checked.

    Value: (numerator, denominator or None).  Thing: ("value", value),
    ("letter", c), ("name", text) or ("rod", left, right).
    """

    def __init__(self, tokens, end_column):
        self.tokens = tokens
        self.pos = 0
        self.end_column = end_column

    def peek(self):
        return self.tokens[self.pos].text if self.pos < len(self.tokens) else ""

    def fail(self):
        if self.pos < len(self.tokens):
            token = self.tokens[self.pos]
            raise MobileError(f"column {token.column}: unexpected {token.text}")
        raise MobileError(f"column {self.end_column}: unexpected end of line")

    def take(self):
        self.pos += 1
        return self.tokens[self.pos - 1].text

    def expect(self, text):
        if self.peek() != text:
            self.fail()
        self.take()

    def end(self):
        if self.pos < len(self.tokens):
            self.fail()

    def number(self):
        if not self.peek()[:1].isdigit():
            self.fail()
        return int(self.take())

    def value(self):
        numerator = self.number()
        if self.peek() != "/":
            return numerator, None
        self.take()
        return numerator, self.number()

    def name(self):
        if not self.peek()[:1].isupper():
            self.fail()
        return self.take()

    def thing(self):
        text = self.peek()
        if text[:1].isdigit():
            return "value", self.value()
        if text[:1].islower():
            return "letter", self.take()
        if text[:1].isupper():
            return "name", self.take()
        self.expect("[")
        left = self.arms()
        self.expect("|")
        right = self.arms()
        self.expect("]")
        return "rod", left, right

    def arms(self):
        arms = [self.arm()]
        while self.peek() == ",":
            self.take()
            arms.append(self.arm())
        return arms

    def arm(self):
        distance = self.value()
        self.expect(":")
        return distance, self.thing()

    def values(self):
        values = [self.value()]
        while self.peek() == ",":
            self.take()
            values.append(self.value())
        return values


def check_references(tokens, definitions):
    for token in tokens:
        text = token.text
        if text[0].isdigit() and not 1 <= int(text) <= 9999:
            raise MobileError(f"column {token.column}: number {text} is out of range")
        if text[0].isupper() and text not in definitions:
            raise MobileError(f"column {token.column}: unknown mobile {text}")


def to_fraction(value):
    numerator, denominator = value
    return Fraction(numerator, denominator or 1)


def build_thing(tree, definitions):
    kind = tree[0]
    if kind == "value":
        return Weight(to_fraction(tree[1]))
    if kind == "letter":
        return Unknown(tree[1])
    if kind == "name":
        return definitions[tree[1]]
    left, right = ([(to_fraction(d), build_thing(t, definitions)) for d, t in side]
                   for side in tree[1:])
    return Rod(left, right)


# ---------------------------------------------------------------- balance

def require_known(thing):
    for letter in letters_in(thing):
        raise MobileError(f"unknown weight {letter}")


def moment(arms):
    return sum(d * total_weight(t) for d, t in arms)


def check(thing):
    require_known(thing)
    all_rods = list(rods(thing))
    lines = [f"weight {total_weight(thing)}, {len(all_rods)} rods, {levels(thing)} levels"]
    for path, rod in all_rods:
        left, right = moment(rod.left), moment(rod.right)
        if left != right:
            lines.append(f"rod {' '.join(path) or 'top'}: left {left}, right {right}")
    if len(lines) == 1:
        lines.append("balanced")
    return lines


def level(thing):
    if not isinstance(thing, Rod):
        return thing
    placed = [(sign * d, level(t))
              for sign, arms in ((-1, thing.left), (1, thing.right)) for d, t in arms]
    weights = [total_weight(t) for _, t in placed]
    centre = sum(p * w for (p, _), w in zip(placed, weights)) / sum(weights)
    moved = sorted(((p - centre, t) for p, t in placed), key=lambda arm: arm[0])
    return Rod([(-p, t) for p, t in moved if p <= 0], [(p, t) for p, t in moved if p > 0])


# ---------------------------------------------------------------- equations

def linear_weight(thing):
    """Weight as {letter: coefficient}; the key "" holds the constant."""
    if isinstance(thing, Weight):
        return {"": thing.value}
    if isinstance(thing, Unknown):
        return {thing.letter: Fraction(1)}
    result = {}
    for _, child in thing.arms():
        for key, value in linear_weight(child).items():
            result[key] = result.get(key, 0) + value
    return result


def balance_equations(thing, letters):
    """Rows [coefficients..., constant] meaning sum + constant = 0."""
    rows = []
    for _, rod in rods(thing):
        total = {}
        for sign, arms in ((1, rod.left), (-1, rod.right)):
            for distance, child in arms:
                for key, value in linear_weight(child).items():
                    total[key] = total.get(key, 0) + sign * distance * value
        rows.append([Fraction(total.get(key, 0)) for key in letters + [""]])
    return rows


def reduce_rows(rows, unknowns):
    """Reduced row echelon form: (list of (pivot, row), solvable)."""
    rows = [list(r) for r in rows]
    pivots = []
    done = 0
    for column in range(unknowns):
        found = next((i for i in range(done, len(rows)) if rows[i][column]), None)
        if found is None:
            continue
        rows[done], rows[found] = rows[found], rows[done]
        lead = rows[done][column]
        rows[done] = [v / lead for v in rows[done]]
        for i, row in enumerate(rows):
            if i != done and row[column]:
                factor = row[column]
                rows[i] = [a - factor * b for a, b in zip(row, rows[done])]
        pivots.append(column)
        done += 1
    solvable = not any(row[-1] for row in rows[done:])
    return list(zip(pivots, rows[:done])), solvable


def solve(thing):
    letters = sorted(set(letters_in(thing)))
    if not letters:
        raise MobileError("no unknown weights")
    reduced, solvable = reduce_rows(balance_equations(thing, letters), len(letters))
    if not solvable:
        return ["no solution"]
    by_pivot = dict(reduced)
    parts = []
    impossible = False
    for column, letter in enumerate(letters):
        row = by_pivot.get(column)
        if row is None or any(row[c] for c in range(len(letters)) if c != column):
            parts.append(f"{letter} is free")
            continue
        value = -row[-1]
        impossible = impossible or value <= 0
        parts.append(f"{letter} = {value}")
    return [", ".join(parts) + (" (impossible)" if impossible else "")]


def arrange(values, thing):
    letters = sorted(set(letters_in(thing)))
    if not letters:
        raise MobileError("no unknown weights")
    if len(letters) > len(values):
        raise MobileError(f"{len(letters)} unknown weights, but only {len(values)} weights")
    reduced, solvable = reduce_rows(balance_equations(thing, letters), len(letters))
    ways = 0
    first = None
    if solvable:
        equations = [row for _, row in reduced]
        available = {}
        for value in values:
            available[value] = available.get(value, 0) + 1
        chosen = []

        def search():
            nonlocal ways, first
            if len(chosen) == len(letters):
                if all(sum(a * b for a, b in zip(row, chosen)) + row[-1] == 0
                       for row in equations):
                    ways += 1
                    first = first or list(chosen)
                return
            for value in available:
                if available[value]:
                    available[value] -= 1
                    chosen.append(value)
                    search()
                    chosen.pop()
                    available[value] += 1

        search()
    if not ways:
        return ["no way"]
    listed = ", ".join(f"{letter} = {value}" for letter, value in zip(letters, first))
    return [f"{ways} ways, first {listed}"]


# ---------------------------------------------------------------- alike

def canonical(thing):
    """A string that is equal for exactly the alike things."""
    if isinstance(thing, Weight):
        return f"w{thing.value}"
    if isinstance(thing, Unknown):
        return f"u{thing.letter}"
    sides = sorted(",".join(sorted(f"{d}:{canonical(t)}" for d, t in side))
                   for side in (thing.left, thing.right))
    return "[" + "|".join(sides) + "]"


# ---------------------------------------------------------------- picture

def require_whole(thing):
    if isinstance(thing, Rod):
        for distance, child in thing.arms():
            if distance.denominator != 1:
                raise MobileError(f"distance {distance} is not whole")
            require_whole(child)


class Picture:
    """Every drawn element is a run of characters in one line."""

    def __init__(self):
        self.lines = {}
        self.clashes = set()

    def add(self, line, column, text_or_rod):
        self.lines.setdefault(line, []).append((column, text_or_rod))

    def draw(self, thing, line, x, scale):
        if isinstance(thing, Weight):
            self.add(line, x, str(thing.value))
            return
        arms = [(x + sign * scale * int(d), t)
                for sign, side in ((-1, thing.left), (1, thing.right)) for d, t in side]
        columns = [column for column, _ in arms]
        if len(set(columns)) != len(columns):
            self.clashes.add(line)
        low, high = min(columns), max(columns)
        # The rod is stored by its ends; its characters are made only when
        # the picture is known to be narrow enough.
        self.add(line, low, (high - low + 1, x - low, [c - low for c in columns]))
        for column, child in arms:
            self.add(line + 1, column, "|")
            self.draw(child, line + 2, column, scale)

    @staticmethod
    def length(item):
        return len(item) if isinstance(item, str) else item[0]

    def render(self):
        for line, items in self.lines.items():
            end = None
            for column, item in sorted(items, key=lambda entry: entry[0]):
                if end is not None and column < end:
                    self.clashes.add(line)
                end = max(end or column, column + self.length(item))
        if self.clashes:
            raise MobileError(f"clash in line {min(self.clashes)}")
        entries = [entry for items in self.lines.values() for entry in items]
        left = min(column for column, _ in entries)
        right = max(column + self.length(item) for column, item in entries)
        if right - left > MAX_PICTURE_WIDTH:
            raise MobileError(f"wider than {MAX_PICTURE_WIDTH}")
        output = []
        for line in sorted(self.lines):
            chars = [" "] * (right - left)
            for column, item in self.lines[line]:
                if not isinstance(item, str):
                    size, middle, marks = item
                    item = ["-"] * size
                    for mark in marks:
                        item[mark] = "o"
                    item[middle] = "+"
                chars[column - left:column - left + len(item)] = item
            output.append("".join(chars).rstrip())
        return output


def draw(scale, thing):
    require_known(thing)
    require_whole(thing)
    picture = Picture()
    picture.draw(thing, 1, 0, scale)
    return picture.render()


# ---------------------------------------------------------------- building

def build(length, values):
    size = len(values)
    best = {}  # bit mask of positions -> (levels, thing) or None

    def solve_set(mask):
        if mask in best:
            return best[mask]
        members = [i for i in range(size) if mask >> i & 1]
        result = None
        if len(members) == 1:
            result = 0, Weight(values[members[0]])
        else:
            first, others = members[0], members[1:]
            total = sum(values[i] for i in members)
            # in order of preference: fewer on the left, then lower positions
            for count in range(len(others)):
                for extra in combinations(others, count):
                    left_mask = sum(1 << i for i in (first,) + extra)
                    left_weight = sum(values[i] for i in (first,) + extra)
                    right_distance = length * left_weight / total
                    if right_distance.denominator != 1:
                        continue
                    left = solve_set(left_mask)
                    right = left and solve_set(mask ^ left_mask)
                    if not right:
                        continue
                    depth = 1 + max(left[0], right[0])
                    if result is None or depth < result[0]:
                        rod = Rod([(length - right_distance, left[1])],
                                  [(right_distance, right[1])])
                        result = depth, rod
        best[mask] = result
        return result

    result = solve_set((1 << size) - 1)
    if not result:
        return ["cannot be built"]
    return [f"{result[0]} levels: {format_thing(result[1])}"]


# ---------------------------------------------------------------- commands

COMMANDS = {"define", "write", "check", "level", "solve", "alike", "draw", "arrange", "build"}
NUMBER_RANGE = {"draw": (1, 9), "build": (2, 60)}


def run_line(line, definitions):
    command = line.strip(" ").split(" ", 1)[0]
    if command not in COMMANDS:
        raise MobileError(f"unknown command {command}")
    start = len(line) - len(line.lstrip(" ")) + len(command)

    number = None
    if command in NUMBER_RANGE:
        match = re.compile(r" *([^ ]+)").match(line, start)
        if not match:
            raise MobileError("wrong number of fields")
        field = match.group(1)
        low, high = NUMBER_RANGE[command]
        if not re.fullmatch(r"[0-9]+", field) or not low <= int(field) <= high:
            raise MobileError(f"bad number {field}")
        number = int(field)
        start = match.end()

    tokens = tokenize(line, start)
    parser = Parser(tokens, len(line.rstrip(" ")) + 1)
    name = None
    values = []
    trees = []
    if command == "define":
        name = parser.name()
        parser.expect("=")
        trees.append(parser.thing())
    elif command == "arrange":
        values = parser.values()
        parser.expect("=")
        trees.append(parser.thing())
    elif command == "build":
        values = parser.values()
    else:
        trees.append(parser.thing())
        if command == "alike":
            parser.expect(",")
            trees.append(parser.thing())
    parser.end()

    check_references(tokens[2:] if command == "define" else tokens, definitions)
    things = []
    for tree in trees:
        thing = build_thing(tree, definitions)
        if thing.count > MAX_WEIGHTS:
            raise MobileError(f"more than {MAX_WEIGHTS} weights")
        things.append(thing)
    values = [to_fraction(v) for v in values]
    if len(values) > MAX_VALUES:
        raise MobileError(f"more than {MAX_VALUES} weights")

    if command == "define":
        definitions[name] = things[0]
        return []
    if command == "write":
        return [format_thing(things[0])]
    if command == "check":
        return check(things[0])
    if command == "level":
        require_known(things[0])
        return [format_thing(level(things[0]))]
    if command == "solve":
        return solve(things[0])
    if command == "alike":
        return ["alike" if canonical(things[0]) == canonical(things[1]) else "different"]
    if command == "draw":
        return draw(number, things[0])
    if command == "arrange":
        return arrange(values, things[0])
    return build(number, values)


def main():
    definitions = {}
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            for output in run_line(line, definitions):
                print(output)
        except MobileError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
