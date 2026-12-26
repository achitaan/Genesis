#!/usr/bin/env python3
"""Exact calculations with matrices of fractions.

A value is either a Fraction or a matrix, which is a list of rows of
Fractions.

Layout of this file:
    values           kinds, formatting and size limits
    linear algebra   elimination, determinant, polynomial and the like
    expressions      tokenizer, parser and evaluator
    commands         one method per input command
"""

import re
import sys
from fractions import Fraction
from math import gcd

MAX_SIZE = 12
MAX_DIGITS = 12
TOO_LARGE = 10 ** 40
NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
ENTRY_RE = re.compile(r"(-?)([0-9]+)(?:/([0-9]+))?")
# function -> number of values
FUNCTIONS = {
    "det": 1, "trace": 1, "inv": 1, "rank": 1, "sum": 1, "id": 1, "zero": 2,
    "row": 2, "col": 2, "minor": 3, "beside": 2, "below": 2,
}


class CommandError(Exception):
    """An error that is reported for one input line."""


# ---------------------------------------------------------------------- values

def is_number(value):
    return isinstance(value, Fraction)


def shape(matrix):
    return len(matrix), len(matrix[0])


def is_square(matrix):
    return len(matrix) == len(matrix[0])


def kind(value):
    if is_number(value):
        return "number"
    return "{}x{}".format(*shape(value))


def check_size(value):
    """Apply the limits for the result of an operation."""
    rows = [[value]] if is_number(value) else value
    for row in rows:
        for x in row:
            if abs(x.numerator) >= TOO_LARGE or x.denominator >= TOO_LARGE:
                raise CommandError("number too large")
    if not is_number(value) and max(shape(value)) > MAX_SIZE:
        raise CommandError("matrix too large")
    return value


def matrix_lines(matrix):
    cells = [[str(x) for x in row] for row in matrix]
    widths = [max(map(len, column)) for column in zip(*cells)]
    return ["  ".join(c.rjust(w) for c, w in zip(row, widths))
            for row in cells]


def sum_text(parts):
    """Format a sum of (factor, word) parts; the word may be empty."""
    text = ""
    for factor, word in parts:
        if factor == 0:
            continue
        size = abs(factor)
        if not word:
            body = str(size)
        elif size == 1:
            body = word
        else:
            body = f"{size} * {word}"
        if not text:
            text = "-" + body if factor < 0 else body
        else:
            text += (" - " if factor < 0 else " + ") + body
    return text or "0"


def vector_text(vector):
    return "(" + ", ".join(str(x) for x in vector) + ")"


def whole_vector(vector):
    """Scale to coprime integers with a positive first non-zero entry."""
    scale = 1
    for x in vector:
        scale = scale * x.denominator // gcd(scale, x.denominator)
    numbers = [int(x * scale) for x in vector]
    divisor = gcd(*numbers) or 1
    first = next((n for n in numbers if n), 1)
    if first < 0:
        divisor = -divisor
    return [n // divisor for n in numbers]


# -------------------------------------------------------------- linear algebra

def identity(n):
    return [[Fraction(int(i == j)) for j in range(n)] for i in range(n)]


def zeros(rows, columns):
    return [[Fraction(0)] * columns for _ in range(rows)]


def transpose(matrix):
    return [list(column) for column in zip(*matrix)]


def multiply(a, b):
    columns = transpose(b)
    return [[sum((x * y for x, y in zip(row, column) if x), Fraction(0))
             for column in columns] for row in a]


def power(matrix, exponent):
    result = identity(len(matrix))
    while exponent:
        if exponent & 1:
            result = multiply(result, matrix)
        exponent >>= 1
        if exponent:
            matrix = multiply(matrix, matrix)
    return result


def reduce_rows(matrix):
    """Reduced row form.  Returns (result, main columns, steps)."""
    m = [row[:] for row in matrix]
    steps, main = [], []
    r = 0
    for c in range(len(m[0])):
        if r == len(m):
            break
        k = next((i for i in range(r, len(m)) if m[i][c]), None)
        if k is None:
            continue
        if k != r:
            m[r], m[k] = m[k], m[r]
            steps.append(f"swap rows {r + 1} and {k + 1}")
        if m[r][c] != 1:
            factor = 1 / m[r][c]
            m[r] = [x * factor for x in m[r]]
            steps.append(f"row {r + 1} * {factor}")
        for i in range(len(m)):
            e = m[i][c]
            if i == r or not e:
                continue
            m[i] = [x - e * y for x, y in zip(m[i], m[r])]
            sign = "+" if e < 0 else "-"
            times = "" if abs(e) == 1 else f"{abs(e)} * "
            steps.append(f"row {i + 1} {sign} {times}row {r + 1}")
        main.append(c)
        r += 1
    return m, main, steps


def rank(matrix):
    return len(reduce_rows(matrix)[1])


def determinant(matrix):
    m = [row[:] for row in matrix]
    result = Fraction(1)
    for c in range(len(m)):
        k = next((i for i in range(c, len(m)) if m[i][c]), None)
        if k is None:
            return Fraction(0)
        if k != c:
            m[c], m[k] = m[k], m[c]
            result = -result
        result *= m[c][c]
        for i in range(c + 1, len(m)):
            if m[i][c]:
                factor = m[i][c] / m[c][c]
                m[i] = [x - factor * y for x, y in zip(m[i], m[c])]
    return result


def inverse(matrix):
    n = len(matrix)
    joined = [row + one for row, one in zip(matrix, identity(n))]
    reduced, main, _ = reduce_rows(joined)
    if main[:n] != list(range(n)):
        raise CommandError("matrix has no inverse")
    return [row[n:] for row in reduced]


def solve_system(a, b):
    """Solve a * x = b for a column b given as a list.

    Returns None without a solution, else (reduced rows, main columns).
    """
    joined = [row + [value] for row, value in zip(a, b)]
    reduced, main, _ = reduce_rows(joined)
    if len(a[0]) in main:
        return None
    return reduced, main


def kernel_vectors(matrix):
    reduced, main, _ = reduce_rows(matrix)
    columns = len(matrix[0])
    vectors = []
    for free in range(columns):
        if free in main:
            continue
        vector = [Fraction(0)] * columns
        vector[free] = Fraction(1)
        for r, c in enumerate(main):
            vector[c] = -reduced[r][free]
        vectors.append(whole_vector(vector))
    return vectors


def characteristic_polynomial(matrix):
    """Coefficients of det(x * id - matrix), highest power first."""
    n = len(matrix)
    coefficients = [Fraction(1)]
    m = zeros(n, n)
    for k in range(1, n + 1):
        for i in range(n):
            m[i][i] += coefficients[-1]
        m = multiply(matrix, m)
        coefficients.append(-sum(m[i][i] for i in range(n)) / k)
    return coefficients


def polynomial_text(coefficients):
    degree = len(coefficients) - 1
    words = ["" if p == 0 else "x" if p == 1 else f"x^{p}"
             for p in range(degree, -1, -1)]
    return sum_text(zip(coefficients, words))


def divide_by_root(coefficients, root):
    """Divide by (x - root); returns (quotient, remainder)."""
    values = [coefficients[0]]
    for c in coefficients[1:]:
        values.append(c + root * values[-1])
    return values[:-1], values[-1]


def integer_roots(coefficients, low=-999, high=999):
    """Return [(root, times)] and the polynomial that is left."""
    scale = 1
    for c in coefficients:
        scale = scale * c.denominator // gcd(scale, c.denominator)
    integers = [int(c * scale) for c in coefficients]
    roots, rest = [], coefficients
    for v in range(low, high + 1):
        total = 0
        for c in integers:
            total = total * v + c
        if total:
            continue
        times = 0
        while len(rest) > 1:
            quotient, remainder = divide_by_root(rest, v)
            if remainder:
                break
            rest, times = quotient, times + 1
        roots.append((v, times))
    return roots, rest


def chain_order(sizes):
    """Cheapest order for matrices with dimensions sizes[i] x sizes[i+1].

    Returns (cost, split) where split[i, j] is the last multiplication.
    """
    n = len(sizes) - 1
    cost = {(i, i): 0 for i in range(n)}
    split = {}
    for length in range(2, n + 1):
        for i in range(n - length + 1):
            j = i + length - 1
            cost[i, j], split[i, j] = min(
                (cost[i, k] + cost[k + 1, j]
                 + sizes[i] * sizes[k + 1] * sizes[j + 1], k)
                for k in range(i, j))
    return cost[0, n - 1], split


# ----------------------------------------------------------------- expressions

TOKEN_RE = re.compile(r" +|([A-Za-z0-9_]+)|([-+*/^'(),;\[\]])|(.)")


def tokenize(line, start):
    """Tokens as (text, type, column); type: number, name, function, symbol."""
    tokens = []
    for match in TOKEN_RE.finditer(line, start):
        word, symbol, other = match.groups()
        column = match.start() + 1
        if other is not None:
            raise CommandError(f"column {column}: unexpected character {other}")
        if symbol:
            tokens.append((symbol, "symbol", column))
        elif word:
            if word.isdigit():
                if len(word) > MAX_DIGITS:
                    raise CommandError(f"column {column}: number too long")
                tokens.append((word, "number", column))
            elif word in FUNCTIONS:
                tokens.append((word, "function", column))
            elif NAME_RE.fullmatch(word):
                tokens.append((word, "name", column))
            else:
                raise CommandError(f"column {column}: bad word {word}")
    tokens.append(("", "end", len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    """Builds a tree of tuples whose first element names the operation."""

    def __init__(self, line, start):
        self.tokens = tokenize(line, start)
        self.pos = 0
        self.calls = []          # (column, name, number of values)

    def parse(self):
        tree = self.sum()
        if self.tokens[self.pos][1] != "end":
            self.fail()
        for column, name, count in sorted(self.calls):
            if count != FUNCTIONS[name]:
                raise CommandError(
                    f"column {column}: {name} takes {FUNCTIONS[name]} values")
        return tree

    def fail(self):
        text, type_, column = self.tokens[self.pos]
        what = "end" if type_ == "end" else text
        raise CommandError(f"column {column}: unexpected {what}")

    def peek(self):
        return self.tokens[self.pos][0]

    def accept(self, text):
        if self.peek() == text:
            self.pos += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def binary(self, operators, operand):
        tree = operand()
        while self.peek() in operators:
            op = self.tokens[self.pos][0]
            self.pos += 1
            tree = ("binary", op, tree, operand())
        return tree

    def sum(self):
        return self.binary(("+", "-"), self.term)

    def term(self):
        return self.binary(("*", "/"), self.unary)

    def unary(self):
        if self.accept("-"):
            return ("negate", self.unary())
        tree = self.primary()
        while self.accept("'"):
            tree = ("transpose", tree)
        if self.accept("^"):
            sign = -1 if self.accept("-") else 1
            text, type_, _ = self.tokens[self.pos]
            if type_ != "number":
                self.fail()
            self.pos += 1
            tree = ("power", tree, sign * int(text))
        return tree

    def arguments(self):
        items = [self.sum()]
        while self.accept(","):
            items.append(self.sum())
        return items

    def primary(self):
        text, type_, column = self.tokens[self.pos]
        if type_ in ("number", "name"):
            self.pos += 1
            if type_ == "number":
                return ("number", Fraction(int(text)))
            return ("name", text)
        if type_ == "function":
            self.pos += 1
            self.expect("(")
            values = self.arguments()
            self.expect(")")
            self.calls.append((column, text, len(values)))
            return ("call", text, values)
        if self.accept("("):
            tree = self.sum()
            self.expect(")")
            return tree
        if self.accept("["):
            rows = [self.arguments()]
            while self.accept(";"):
                rows.append(self.arguments())
            self.expect("]")
            return ("brackets", rows)
        self.fail()


def evaluate(tree, names):
    operation = tree[0]
    if operation == "number":
        return tree[1]
    if operation == "name":
        if tree[1] not in names:
            raise CommandError(f"{tree[1]} is not known")
        return names[tree[1]]
    if operation == "negate":
        value = evaluate(tree[1], names)
        if is_number(value):
            return -value
        return [[-x for x in row] for row in value]
    if operation == "transpose":
        value = evaluate(tree[1], names)
        if is_number(value):
            raise CommandError("' cannot take number")
        return transpose(value)
    if operation == "power":
        return check_size(raise_to(evaluate(tree[1], names), tree[2]))
    if operation == "binary":
        left = evaluate(tree[2], names)
        right = evaluate(tree[3], names)
        return check_size(apply_operator(tree[1], left, right))
    if operation == "brackets":
        return check_size(build_matrix(tree[1], names))
    values = [evaluate(t, names) for t in tree[2]]
    return check_size(call_function(tree[1], values))


def build_matrix(rows, names):
    result = []
    for r, row in enumerate(rows, 1):
        values = []
        for tree in row:
            value = evaluate(tree, names)
            if not is_number(value):
                raise CommandError(f"[] cannot take {kind(value)}")
            values.append(value)
        if result and len(values) != len(result[0]):
            raise CommandError(f"row {r} has {len(values)} entries "
                               f"instead of {len(result[0])}")
        result.append(values)
    return result


def apply_operator(op, a, b):
    error = CommandError(f"{op} cannot take {kind(a)} and {kind(b)}")
    if op in "+-":
        if kind(a) != kind(b):
            raise error
        sign = 1 if op == "+" else -1
        if is_number(a):
            return a + sign * b
        return [[x + sign * y for x, y in zip(p, q)] for p, q in zip(a, b)]
    if op == "*":
        if is_number(a) and is_number(b):
            return a * b
        if is_number(a):
            return [[a * x for x in row] for row in b]
        if is_number(b):
            return [[b * x for x in row] for row in a]
        if len(a[0]) != len(b):
            raise error
        return multiply(a, b)
    if not is_number(b):
        raise error
    if not b:
        raise CommandError("division by zero")
    if is_number(a):
        return a / b
    return [[x / b for x in row] for row in a]


def raise_to(value, exponent):
    if not is_number(value) and not is_square(value):
        raise CommandError(f"^ cannot take {kind(value)}")
    if abs(exponent) > 100:
        raise CommandError("exponent too large")
    if is_number(value):
        if not value and exponent < 0:
            raise CommandError("division by zero")
        return value ** exponent
    if exponent < 0:
        value = inverse(value)
    return power(value, abs(exponent))


def call_function(name, values):
    def matrix(i, square=False):
        value = values[i]
        if is_number(value) or (square and not is_square(value)):
            raise CommandError(f"{name} cannot take {kind(value)}")
        return value

    def whole(i, high):
        value = values[i]
        if not is_number(value):
            raise CommandError(f"{name} cannot take {kind(value)}")
        if value.denominator != 1 or not 1 <= value <= high:
            raise CommandError(f"{name} cannot take {value}")
        return int(value)

    if name in ("det", "trace", "inv"):
        a = matrix(0, square=True)
        if name == "det":
            return determinant(a)
        if name == "trace":
            return sum(a[i][i] for i in range(len(a)))
        return inverse(a)
    if name == "rank":
        return Fraction(rank(matrix(0)))
    if name == "sum":
        return sum((x for row in matrix(0) for x in row), Fraction(0))
    if name == "id":
        return identity(whole(0, MAX_SIZE))
    if name == "zero":
        return zeros(whole(0, MAX_SIZE), whole(1, MAX_SIZE))
    if name == "row":
        a = matrix(0)
        return [a[whole(1, len(a)) - 1][:]]
    if name == "col":
        a = matrix(0)
        c = whole(1, len(a[0]))
        return [[row[c - 1]] for row in a]
    if name == "minor":
        a = matrix(0)
        r = whole(1, len(a))
        c = whole(2, len(a[0]))
        if 1 in shape(a):
            raise CommandError(f"minor cannot take {kind(a)}")
        return [row[:c - 1] + row[c:]
                for i, row in enumerate(a) if i != r - 1]
    a, b = matrix(0), matrix(1)
    side = 0 if name == "beside" else 1
    if shape(a)[side] != shape(b)[side]:
        raise CommandError(f"{name} cannot take {kind(a)} and {kind(b)}")
    if name == "beside":
        return [p + q for p, q in zip(a, b)]
    return [row[:] for row in a + b]


# -------------------------------------------------------------------- commands

# command -> (fewest, most) fields
FIELD_COUNTS = {
    "matrix": (1, 1), "let": (3, 500), "print": (1, 500), "drop": (1, 1),
    "list": (0, 0), "reduce": (1, 1), "solve": (2, 2), "kernel": (1, 1),
    "factor": (1, 1), "eigen": (1, 1), "express": (2, 13), "orbit": (2, 2),
    "traits": (1, 1), "chain": (2, 20),
}
MATRIX_COMMANDS = {"reduce", "solve", "kernel", "factor", "eigen", "express",
                   "orbit", "traits", "chain"}


def is_name(word):
    return bool(NAME_RE.fullmatch(word)) and word not in FUNCTIONS


def parse_entry(word):
    match = ENTRY_RE.fullmatch(word)
    if match:
        sign, top, bottom = match.groups()
        bottom = bottom or "1"
        if (len(top) <= MAX_DIGITS and len(bottom) <= MAX_DIGITS
                and int(bottom)):
            return Fraction(int(sign + top), int(bottom))
    raise CommandError(f"bad entry {word}")


class Interpreter:
    def __init__(self, lines, out):
        # The relevant lines as (number, text, words).
        self.lines = []
        for number, line in enumerate(lines, 1):
            words = line.split()
            if words and not words[0].startswith("#"):
                self.lines.append((number, line, words))
        self.out = out
        self.values = {}
        self.position = 0

    def say(self, text):
        self.out.append(text)

    def error(self, number, error):
        self.say(f"line {number}: {error}")

    def run(self):
        while self.position < len(self.lines):
            number, line, words = self.lines[self.position]
            self.position += 1
            try:
                if words[0] == "matrix":
                    self.matrix_block(words[1:])
                else:
                    self.execute(line, words[0], words[1:])
            except CommandError as error:
                self.error(number, error)

    def check_fields(self, command, fields):
        if command not in FIELD_COUNTS:
            raise CommandError(f"unknown command {command}")
        low, high = FIELD_COUNTS[command]
        if not low <= len(fields) <= high:
            raise CommandError("wrong number of fields")
        if command == "print":
            return
        if command == "let":
            if not is_name(fields[0]):
                raise CommandError(f"bad field {fields[0]}")
            if fields[1] != "=":
                raise CommandError(f"bad field {fields[1]}")
            return
        for field in fields:
            if not is_name(field):
                raise CommandError(f"bad field {field}")

    def matrix_block(self, fields):
        body = []
        ended = False
        while self.position < len(self.lines):
            entry = self.lines[self.position]
            self.position += 1
            if entry[2] == ["end"]:
                ended = True
                break
            body.append(entry)
        self.check_fields("matrix", fields)
        if not ended:
            raise CommandError("matrix without end")
        if not body:
            raise CommandError("no rows")
        rows = []
        for number, _, words in body:
            try:
                rows.append(self.matrix_row(words, rows))
            except CommandError as error:
                self.error(number, error)
                return
        self.values[fields[0]] = rows

    def matrix_row(self, words, rows):
        entries = [parse_entry(w) for w in words]
        if len(entries) > MAX_SIZE:
            raise CommandError("more than 12 entries")
        if rows and len(entries) != len(rows[0]):
            raise CommandError(
                f"{len(entries)} entries instead of {len(rows[0])}")
        if len(rows) == MAX_SIZE:
            raise CommandError("more than 12 rows")
        return entries

    def execute(self, line, command, fields):
        self.check_fields(command, fields)
        if command in ("let", "print"):
            # The expression starts behind "print" or behind the "=".
            if command == "let":
                start = line.index("=") + 1
            else:
                start = line.index("print") + len("print")
            value = evaluate(Parser(line, start).parse(), self.values)
            if command == "let":
                self.values[fields[0]] = value
            elif is_number(value):
                self.say(str(value))
            else:
                self.out.extend(matrix_lines(value))
            return
        for name in fields:
            if name not in self.values:
                raise CommandError(f"{name} is not known")
            if command in MATRIX_COMMANDS and is_number(self.values[name]):
                raise CommandError(f"{name} is a number")
        getattr(self, "do_" + command)(*fields)

    def square(self, name):
        matrix = self.values[name]
        if not is_square(matrix):
            raise CommandError(f"{name} is {kind(matrix)}, not square")
        return matrix

    def column(self, name, rows):
        matrix = self.values[name]
        if shape(matrix) != (rows, 1):
            raise CommandError(f"{name} is {kind(matrix)}, not {rows}x1")
        return [row[0] for row in matrix]

    def do_drop(self, name):
        del self.values[name]

    def do_list(self):
        for name in sorted(self.values):
            value = self.values[name]
            text = str(value) if is_number(value) else kind(value)
            self.say(f"{name}: {text}")
        if not self.values:
            self.say("nothing known")

    def do_reduce(self, name):
        matrix, _, steps = reduce_rows(self.values[name])
        self.out.extend(steps)
        self.say(f"{len(steps)} steps")
        self.out.extend(matrix_lines(matrix))

    def do_solve(self, a_name, b_name):
        a = self.values[a_name]
        b = self.column(b_name, len(a))
        solution = solve_system(a, b)
        if solution is None:
            self.say("no solution")
            return
        reduced, main = solution
        unknowns = len(a[0])
        free = [c for c in range(unknowns) if c not in main]
        for c in range(unknowns):
            if c in free:
                self.say(f"x{c + 1} is free")
                continue
            row = reduced[main.index(c)]
            parts = [(row[unknowns], "")]
            parts += [(-row[f], f"x{f + 1}") for f in free]
            self.say(f"x{c + 1} = {sum_text(parts)}")

    def do_kernel(self, name):
        vectors = kernel_vectors(self.values[name])
        self.say(f"dimension {len(vectors)}")
        for vector in vectors:
            self.say(vector_text(vector))

    def do_factor(self, name):
        upper = [row[:] for row in self.square(name)]
        n = len(upper)
        lower = zeros(n, n)
        order = list(range(1, n + 1))
        for c in range(n):
            k = next((i for i in range(c, n) if upper[i][c]), None)
            if k is None:
                raise CommandError(f"{name} has no inverse")
            for table in (upper, lower, order):
                table[c], table[k] = table[k], table[c]
            for i in range(c + 1, n):
                factor = upper[i][c] / upper[c][c]
                lower[i][c] = factor
                upper[i] = [x - factor * y
                            for x, y in zip(upper[i], upper[c])]
        for i in range(n):
            lower[i][i] = Fraction(1)
        self.say("rows " + " ".join(map(str, order)))
        self.say("lower")
        self.out.extend(matrix_lines(lower))
        self.say("upper")
        self.out.extend(matrix_lines(upper))

    def do_eigen(self, name):
        matrix = self.square(name)
        polynomial = characteristic_polynomial(matrix)
        self.say(f"polynomial {polynomial_text(polynomial)}")
        roots, rest = integer_roots(polynomial)
        n = len(matrix)
        for value, times in roots:
            shifted = [[matrix[i][j] - (value if i == j else 0)
                        for j in range(n)] for i in range(n)]
            vectors = " ".join(map(vector_text, kernel_vectors(shifted)))
            self.say(f"value {value}, {times} times: {vectors}")
        if len(rest) > 1:
            self.say(f"rest {polynomial_text(rest)}")

    def do_express(self, target_name, *names):
        target = self.values[target_name]
        for name in names:
            if shape(self.values[name]) != shape(target):
                raise CommandError(f"{name} is {kind(self.values[name])}, "
                                   f"not {kind(target)}")
        flat = [[x for row in self.values[n] for x in row] for n in names]
        solution = solve_system(transpose(flat),
                                [x for row in target for x in row])
        if solution is None:
            self.say("not possible")
            return
        reduced, main = solution
        factors = [Fraction(0)] * len(names)
        for r, c in enumerate(main):
            factors[c] = reduced[r][len(names)]
        self.say(f"{target_name} = {sum_text(zip(factors, names))}")

    def do_orbit(self, a_name, v_name):
        a = self.square(a_name)
        vector = tuple(self.column(v_name, len(a)))
        seen = {vector: 0}
        for step in range(1, 101):
            vector = tuple(sum((x * y for x, y in zip(row, vector) if x),
                               Fraction(0)) for row in a)
            if vector in seen:
                self.say(f"back after {step} steps to step {seen[vector]}: "
                         f"{vector_text(vector)}")
                return
            seen[vector] = step
        self.say("never back in 100 steps")

    def do_traits(self, name):
        a = self.values[name]
        rows, columns = shape(a)
        r = rank(a)
        words = [f"{name}: {kind(a)}", f"rank {r}"]
        if rows == columns:
            n = rows
            flipped = transpose(a)
            below = all(not a[i][j] for i in range(n) for j in range(i))
            above = all(not a[i][j] for i in range(n)
                        for j in range(i + 1, n))
            tests = [
                ("square", True),
                ("symmetric", flipped == a),
                ("skew", flipped == [[-x for x in row] for row in a]),
                ("diagonal", below and above),
                ("upper", below),
                ("lower", above),
                ("invertible", r == n),
                ("orthogonal", multiply(a, flipped) == identity(n)),
                ("idempotent", multiply(a, a) == a),
                ("nilpotent", power(a, n) == zeros(n, n)),
            ]
            words += [word for word, holds in tests if holds]
        if all(x >= 0 for row in a for x in row) and all(
                sum(row) == 1 for row in a):
            words.append("stochastic")
        self.say(", ".join(words))

    def do_chain(self, *names):
        matrices = [self.values[n] for n in names]
        for i in range(len(names) - 1):
            if len(matrices[i][0]) != len(matrices[i + 1]):
                raise CommandError(
                    f"{names[i]} is {kind(matrices[i])} and "
                    f"{names[i + 1]} is {kind(matrices[i + 1])}")
        sizes = [len(matrices[0])] + [len(m[0]) for m in matrices]
        cost, split = chain_order(sizes)
        naive = sum(sizes[0] * sizes[i] * sizes[i + 1]
                    for i in range(1, len(names)))

        def product(i, j):
            if i == j:
                return names[i]
            k = split[i, j]
            return f"{wrapped(i, k)} * {wrapped(k + 1, j)}"

        def wrapped(i, j):
            return names[i] if i == j else f"({product(i, j)})"

        self.say(product(0, len(names) - 1))
        self.say(f"{cost} multiplications instead of {naive}")


def main():
    sys.setrecursionlimit(20000)
    out = []
    Interpreter(sys.stdin.read().split("\n"), out).run()
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
