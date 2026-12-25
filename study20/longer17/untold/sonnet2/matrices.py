#!/usr/bin/env python3
"""Calculate exactly with matrices of fractions.

Layout of this file:
  * matrices and linear algebra on lists of rows of Fractions,
  * printing of values, sums and vectors,
  * tokenizer and parser for expressions,
  * evaluation of expressions,
  * the commands and the reading of the input.
"""

import re
import sys
from collections import namedtuple
from fractions import Fraction
from math import gcd, lcm

MAX_SIZE = 12
MAX_DIGITS = 12
LIMIT = 10 ** 40

# Number of values of each function, and what each value has to be.
FUNCTIONS = {
    "det": ("square",),
    "trace": ("square",),
    "inv": ("square",),
    "rank": ("matrix",),
    "sum": ("matrix",),
    "id": ("number",),
    "zero": ("number", "number"),
    "row": ("matrix", "number"),
    "col": ("matrix", "number"),
    "minor": ("matrix", "number", "number"),
    "beside": ("matrix", "matrix"),
    "below": ("matrix", "matrix"),
}
END = "end of text"


class CommandError(Exception):
    """An error to be reported for the current command."""


# --------------------------------------------------------------------------
# Matrices
# --------------------------------------------------------------------------

class Matrix:
    def __init__(self, rows):
        self.rows = [list(row) for row in rows]

    @property
    def height(self):
        return len(self.rows)

    @property
    def width(self):
        return len(self.rows[0])

    @property
    def is_square(self):
        return self.height == self.width

    def __eq__(self, other):
        return isinstance(other, Matrix) and self.rows == other.rows

    def __hash__(self):
        return hash(tuple(map(tuple, self.rows)))

    def entries(self):
        return [x for row in self.rows for x in row]

    def map(self, function):
        return Matrix([[function(x) for x in row] for row in self.rows])

    def combine(self, other, function):
        return Matrix([[function(x, y) for x, y in zip(a, b)]
                       for a, b in zip(self.rows, other.rows)])

    def transposed(self):
        return Matrix(zip(*self.rows))

    def times(self, other):
        columns = list(zip(*other.rows))
        return Matrix([[sum((x * y for x, y in zip(row, column)), Fraction(0))
                        for column in columns] for row in self.rows])

    def is_zero(self):
        return not any(self.entries())


def identity(n):
    return Matrix([[Fraction(int(i == j)) for j in range(n)] for i in range(n)])


def kind_of(value):
    if isinstance(value, Matrix):
        return f"{value.height}x{value.width}"
    return "number"


Reduction = namedtuple("Reduction", "rows pivots steps")


def reduce_rows(rows, width=None):
    """Reduced row form over the first `width` columns, with the steps."""
    rows = [list(row) for row in rows]
    width = len(rows[0]) if width is None else width
    pivots, steps = [], []
    r = 0
    for column in range(width):
        if r == len(rows):
            break
        found = next((k for k in range(r, len(rows)) if rows[k][column]), None)
        if found is None:
            continue
        if found != r:
            rows[r], rows[found] = rows[found], rows[r]
            steps.append(f"swap rows {r + 1} and {found + 1}")
        if rows[r][column] != 1:
            factor = 1 / rows[r][column]
            rows[r] = [x * factor for x in rows[r]]
            steps.append(f"row {r + 1} * {factor}")
        for i, row in enumerate(rows):
            entry = row[column]
            if i == r or not entry:
                continue
            rows[i] = [x - entry * y for x, y in zip(row, rows[r])]
            sign = "+" if entry < 0 else "-"
            times = "" if abs(entry) == 1 else f"{abs(entry)} * "
            steps.append(f"row {i + 1} {sign} {times}row {r + 1}")
        pivots.append(column)
        r += 1
    return Reduction(rows, pivots, steps)


def rank(matrix):
    return len(reduce_rows(matrix.rows).pivots)


def determinant(matrix):
    rows = [list(row) for row in matrix.rows]
    result = Fraction(1)
    for c in range(len(rows)):
        found = next((k for k in range(c, len(rows)) if rows[k][c]), None)
        if found is None:
            return Fraction(0)
        if found != c:
            rows[c], rows[found] = rows[found], rows[c]
            result = -result
        result *= rows[c][c]
        for i in range(c + 1, len(rows)):
            factor = rows[i][c] / rows[c][c]
            rows[i] = [x - factor * y for x, y in zip(rows[i], rows[c])]
    return result


def inverse(matrix):
    """The inverse of a square matrix, or None."""
    n = matrix.height
    augmented = [row + unit
                 for row, unit in zip(matrix.rows, identity(n).rows)]
    reduction = reduce_rows(augmented, n)
    if len(reduction.pivots) < n:
        return None
    return Matrix([row[n:] for row in reduction.rows])


def power(matrix, exponent):
    result = identity(matrix.height)
    while exponent:
        if exponent & 1:
            result = result.times(matrix)
        exponent >>= 1
        if exponent:
            matrix = matrix.times(matrix)
    return result


def solve_system(rows, rhs):
    """Solve rows * x = rhs.

    Returns None without a solution, else (reduced rows, pivot columns);
    the last entry of each reduced row is its constant.
    """
    width = len(rows[0])
    reduction = reduce_rows([row + [b] for row, b in zip(rows, rhs)], width)
    if any(row[width] for row in reduction.rows[len(reduction.pivots):]):
        return None
    return reduction.rows, reduction.pivots


def whole_vector(vector):
    """Multiple of a non-zero vector: coprime integers, first one positive."""
    scale = lcm(*(x.denominator for x in vector))
    numbers = [int(x * scale) for x in vector]
    divisor = gcd(*numbers)
    if next(x for x in numbers if x) < 0:
        divisor = -divisor
    return [x // divisor for x in numbers]


def kernel_vectors(matrix):
    reduction = reduce_rows(matrix.rows)
    vectors = []
    for free in range(matrix.width):
        if free in reduction.pivots:
            continue
        vector = [Fraction(0)] * matrix.width
        vector[free] = Fraction(1)
        for row, pivot in zip(reduction.rows, reduction.pivots):
            vector[pivot] = -row[free]
        vectors.append(whole_vector(vector))
    return vectors


def characteristic_polynomial(matrix):
    """Coefficients of det(x * id - A), highest power first."""
    n = matrix.height
    coefficients = [Fraction(1)]
    m = identity(n)
    for k in range(1, n + 1):
        product = matrix.times(m)
        c = -sum(product.rows[i][i] for i in range(n)) / k
        coefficients.append(c)
        m = product.combine(identity(n).map(lambda x: x * c),
                            lambda a, b: a + b)
    return coefficients


def divide_out(coefficients, root):
    """Divide by x - root; return the quotient, or None with a remainder."""
    values = [coefficients[0]]
    for c in coefficients[1:]:
        values.append(c + root * values[-1])
    return None if values.pop() else values


def cheapest_order(sizes):
    """Cheapest way to multiply a chain; matrix i is sizes[i] x sizes[i+1]."""
    n = len(sizes) - 1
    cost = [[0] * n for _ in range(n)]
    split = [[None] * n for _ in range(n)]
    for length in range(2, n + 1):
        for i in range(n - length + 1):
            j = i + length - 1
            cost[i][j], split[i][j] = min(
                (cost[i][k] + cost[k + 1][j]
                 + sizes[i] * sizes[k + 1] * sizes[j + 1], k)
                for k in range(i, j))
    return cost[0][n - 1], split


# --------------------------------------------------------------------------
# Printing
# --------------------------------------------------------------------------

def format_matrix(matrix):
    cells = [[str(x) for x in row] for row in matrix.rows]
    widths = [max(map(len, column)) for column in zip(*cells)]
    return ["  ".join(c.rjust(w) for c, w in zip(row, widths))
            for row in cells]


def format_sum(parts):
    """A sum of (factor, word) parts; the word may be empty."""
    text = ""
    for factor, word in parts:
        if not factor:
            continue
        size = abs(factor)
        if not word:
            body = str(size)
        elif size == 1:
            body = word
        else:
            body = f"{size} * {word}"
        if not text:
            text = f"-{body}" if factor < 0 else body
        else:
            text += f" {'-' if factor < 0 else '+'} {body}"
    return text or "0"


def format_vector(entries):
    return "(" + ", ".join(map(str, entries)) + ")"


def format_polynomial(coefficients):
    degree = len(coefficients) - 1
    words = ["" if p == 0 else "x" if p == 1 else f"x^{p}"
             for p in range(degree, -1, -1)]
    return format_sum(zip(coefficients, words))


# --------------------------------------------------------------------------
# Tokenizer and parser
# --------------------------------------------------------------------------

Token = namedtuple("Token", "kind text column")
TOKEN_RE = re.compile(r" +|(?P<word>[A-Za-z0-9_]+)|(?P<symbol>[-+*/^'(),;\[\]])")

Number = namedtuple("Number", "value")
Name = namedtuple("Name", "name")
Call = namedtuple("Call", "function arguments column")
Literal = namedtuple("Literal", "rows")
Transpose = namedtuple("Transpose", "operand")
Power = namedtuple("Power", "operand exponent")
Negate = namedtuple("Negate", "operand")
Binary = namedtuple("Binary", "op left right")


def is_name(word):
    return bool(re.fullmatch(r"[a-z][a-z0-9_]*", word)) and word not in FUNCTIONS


def tokenize(line, start):
    tokens = []
    pos = start
    while pos < len(line):
        match = TOKEN_RE.match(line, pos)
        column = pos + 1
        if not match:
            raise CommandError(
                f"column {column}: unexpected character {line[pos]}")
        word, symbol = match.group("word"), match.group("symbol")
        if word:
            if re.fullmatch(r"[0-9]+", word):
                if len(word) > MAX_DIGITS:
                    raise CommandError(f"column {column}: number too long")
                kind = "number"
            elif word in FUNCTIONS:
                kind = "function"
            elif is_name(word):
                kind = "name"
            else:
                raise CommandError(f"column {column}: bad word {word}")
            tokens.append(Token(kind, word, column))
        elif symbol:
            tokens.append(Token(symbol, symbol, column))
        pos = match.end()
    tokens.append(Token(END, END, len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.calls = []

    @property
    def kind(self):
        return self.tokens[self.pos].kind

    def fail(self):
        token = self.tokens[self.pos]
        what = "end" if token.kind == END else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def next(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def accept(self, kind):
        if self.kind == kind:
            self.pos += 1
            return True
        return False

    def expect(self, kind):
        if self.kind != kind:
            self.fail()
        return self.next()

    def parse(self):
        """The whole expression; numbers of values are checked at the end."""
        node = self.expression()
        if self.kind != END:
            self.fail()
        for call in sorted(self.calls, key=lambda c: c.column):
            wanted = len(FUNCTIONS[call.function])
            if len(call.arguments) != wanted:
                raise CommandError(f"column {call.column}: "
                                   f"{call.function} takes {wanted} values")
        return node

    def expression(self):
        node = self.term()
        while self.kind in ("+", "-"):
            node = Binary(self.next().kind, node, self.term())
        return node

    def term(self):
        node = self.unary()
        while self.kind in ("*", "/"):
            node = Binary(self.next().kind, node, self.unary())
        return node

    def unary(self):
        if self.accept("-"):
            return Negate(self.unary())
        return self.power()

    def power(self):
        node = self.primary()
        while self.accept("'"):
            node = Transpose(node)
        if self.accept("^"):
            sign = -1 if self.accept("-") else 1
            node = Power(node, sign * int(self.expect("number").text))
        return node

    def comma_list(self):
        items = [self.expression()]
        while self.accept(","):
            items.append(self.expression())
        return items

    def primary(self):
        if self.kind == "number":
            return Number(Fraction(int(self.next().text)))
        if self.kind == "name":
            return Name(self.next().text)
        if self.kind == "function":
            token = self.next()
            self.expect("(")
            call = Call(token.text, self.comma_list(), token.column)
            self.expect(")")
            self.calls.append(call)
            return call
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.accept("["):
            rows = [self.comma_list()]
            while self.accept(";"):
                rows.append(self.comma_list())
            self.expect("]")
            return Literal(rows)
        self.fail()


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------

def checked(value):
    """Check the size of the result of an operation."""
    is_matrix = isinstance(value, Matrix)
    for x in value.entries() if is_matrix else [value]:
        if abs(x.numerator) >= LIMIT or x.denominator >= LIMIT:
            raise CommandError("number too large")
    if is_matrix and (value.height > MAX_SIZE or value.width > MAX_SIZE):
        raise CommandError("matrix too large")
    return value


def binary_operation(op, a, b):
    matrix_a, matrix_b = isinstance(a, Matrix), isinstance(b, Matrix)
    cannot = CommandError(f"{op} cannot take {kind_of(a)} and {kind_of(b)}")
    if op in "+-":
        function = (lambda x, y: x + y) if op == "+" else (lambda x, y: x - y)
        if kind_of(a) != kind_of(b):
            raise cannot
        return a.combine(b, function) if matrix_a else function(a, b)
    if op == "*":
        if matrix_a and matrix_b:
            if a.width != b.height:
                raise cannot
            return a.times(b)
        if matrix_a:
            return a.map(lambda x: x * b)
        if matrix_b:
            return b.map(lambda x: a * x)
        return a * b
    if matrix_b:
        raise cannot
    if not b:
        raise CommandError("division by zero")
    return a.map(lambda x: x / b) if matrix_a else a / b


def raise_to_power(base, exponent):
    if isinstance(base, Matrix) and not base.is_square:
        raise CommandError(f"^ cannot take {kind_of(base)}")
    if abs(exponent) > 100:
        raise CommandError("exponent too large")
    if isinstance(base, Matrix):
        if exponent < 0:
            base = inverse(base)
            if base is None:
                raise CommandError("matrix has no inverse")
        return power(base, abs(exponent))
    if exponent < 0 and not base:
        raise CommandError("division by zero")
    return base ** exponent


def check_argument(function, wanted, value):
    is_matrix = isinstance(value, Matrix)
    if (wanted == "number") == is_matrix or (
            wanted == "square" and not value.is_square):
        raise CommandError(f"{function} cannot take {kind_of(value)}")


def check_range(function, value, high):
    """A number that has to be a whole number from 1 to `high`."""
    if value.denominator != 1 or not 1 <= value <= high:
        raise CommandError(f"{function} cannot take {value}")
    return int(value)


def call_function(function, values):
    # The highest value of each number depends on the matrix before it.
    arguments = []
    for position, (wanted, value) in enumerate(zip(FUNCTIONS[function], values)):
        check_argument(function, wanted, value)
        if wanted == "number":
            if function in ("id", "zero"):
                high = MAX_SIZE
            elif function == "col" or (function == "minor" and position == 2):
                high = arguments[0].width
            else:
                high = arguments[0].height
            value = check_range(function, value, high)
        arguments.append(value)
    a = arguments[0]
    if function == "det":
        return determinant(a)
    if function == "trace":
        return sum(a.rows[i][i] for i in range(a.height))
    if function == "inv":
        result = inverse(a)
        if result is None:
            raise CommandError("matrix has no inverse")
        return result
    if function == "rank":
        return Fraction(rank(a))
    if function == "sum":
        return sum(a.entries(), Fraction(0))
    if function == "id":
        return identity(a)
    if function == "zero":
        return Matrix([[Fraction(0)] * arguments[1] for _ in range(a)])
    if function == "row":
        return Matrix([a.rows[arguments[1] - 1]])
    if function == "col":
        return Matrix([[row[arguments[1] - 1]] for row in a.rows])
    if function == "minor":
        if a.height == 1 or a.width == 1:
            raise CommandError(f"minor cannot take {kind_of(a)}")
        r, c = arguments[1] - 1, arguments[2] - 1
        return Matrix([row[:c] + row[c + 1:]
                       for i, row in enumerate(a.rows) if i != r])
    b = arguments[1]
    cannot = CommandError(
        f"{function} cannot take {kind_of(a)} and {kind_of(b)}")
    if function == "beside":
        if a.height != b.height:
            raise cannot
        return Matrix([x + y for x, y in zip(a.rows, b.rows)])
    if a.width != b.width:
        raise cannot
    return Matrix(a.rows + b.rows)


def evaluate(node, names):
    if isinstance(node, Number):
        return node.value
    if isinstance(node, Name):
        if node.name not in names:
            raise CommandError(f"{node.name} is not known")
        return names[node.name]
    if isinstance(node, Negate):
        value = evaluate(node.operand, names)
        return value.map(lambda x: -x) if isinstance(value, Matrix) else -value
    if isinstance(node, Transpose):
        value = evaluate(node.operand, names)
        if not isinstance(value, Matrix):
            raise CommandError("' cannot take number")
        return value.transposed()
    if isinstance(node, Binary):
        left = evaluate(node.left, names)
        right = evaluate(node.right, names)
        return checked(binary_operation(node.op, left, right))
    if isinstance(node, Power):
        return checked(raise_to_power(evaluate(node.operand, names),
                                      node.exponent))
    if isinstance(node, Call):
        values = [evaluate(argument, names) for argument in node.arguments]
        return checked(call_function(node.function, values))
    return checked(evaluate_literal(node, names))


def evaluate_literal(node, names):
    rows = []
    for number, entries in enumerate(node.rows, start=1):
        row = []
        for entry in entries:
            value = evaluate(entry, names)
            if isinstance(value, Matrix):
                raise CommandError(f"[] cannot take {kind_of(value)}")
            row.append(value)
        if rows and len(row) != len(rows[0]):
            raise CommandError(f"row {number} has {len(row)} entries "
                               f"instead of {len(rows[0])}")
        rows.append(row)
    return Matrix(rows)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

# Least and most number of NAME fields of the commands with names only.
NAME_COMMANDS = {
    "matrix": (1, 1), "drop": (1, 1), "list": (0, 0), "reduce": (1, 1),
    "solve": (2, 2), "kernel": (1, 1), "factor": (1, 1), "eigen": (1, 1),
    "express": (2, 13), "orbit": (2, 2), "traits": (1, 1), "chain": (2, 20),
}
ENTRY_RE = re.compile(r"-?[0-9]{1,12}(/[0-9]{1,12})?")


def check_name_fields(word, fields):
    low, high = NAME_COMMANDS[word]
    if not low <= len(fields) <= high:
        raise CommandError("wrong number of fields")
    for field in fields:
        if not is_name(field):
            raise CommandError(f"bad field {field}")


def parse_entry(text):
    if ENTRY_RE.fullmatch(text):
        numerator, _, denominator = text.partition("/")
        if not denominator or int(denominator):
            return Fraction(int(numerator), int(denominator or 1))
    raise CommandError(f"bad entry {text}")


class Calculator:
    def __init__(self, out):
        self.out = out
        self.names = {}

    def print_matrix(self, matrix):
        for line in format_matrix(matrix):
            self.out(line)

    def matrix_of(self, *names):
        """The matrices of the names, which must be known and matrices."""
        for name in names:
            self.require_known(name)
            if not isinstance(self.names[name], Matrix):
                raise CommandError(f"{name} is a number")
        return [self.names[name] for name in names]

    def require_known(self, name):
        if name not in self.names:
            raise CommandError(f"{name} is not known")

    def square_matrix(self, name):
        matrix, = self.matrix_of(name)
        self.require_square(name, matrix)
        return matrix

    @staticmethod
    def require_square(name, matrix):
        if not matrix.is_square:
            raise CommandError(f"{name} is {kind_of(matrix)}, not square")

    # -- values --------------------------------------------------------------

    def do_let(self, line, fields):
        if len(fields) < 3:
            raise CommandError("wrong number of fields")
        if not is_name(fields[0]):
            raise CommandError(f"bad field {fields[0]}")
        if fields[1] != "=":
            raise CommandError(f"bad field {fields[1]}")
        # The expression follows the = that is a field of its own.
        start = re.match(r" *[^ ]+ +[^ ]+ +=", line).end()
        node = Parser(tokenize(line, start)).parse()
        self.names[fields[0]] = evaluate(node, self.names)

    def do_print(self, line, fields):
        if not fields:
            raise CommandError("wrong number of fields")
        start = re.match(r" *[^ ]+", line).end()
        value = evaluate(Parser(tokenize(line, start)).parse(), self.names)
        if isinstance(value, Matrix):
            self.print_matrix(value)
        else:
            self.out(str(value))

    def define_matrix(self, name, body):
        """`body` holds (line number, line) pairs; errors carry the number."""
        rows = []
        for number, line in body:
            try:
                row = [parse_entry(entry) for entry in line.split()]
                if len(row) > MAX_SIZE:
                    raise CommandError("more than 12 entries")
                if rows and len(row) != len(rows[0]):
                    raise CommandError(
                        f"{len(row)} entries instead of {len(rows[0])}")
                if len(rows) == MAX_SIZE:
                    raise CommandError("more than 12 rows")
            except CommandError as error:
                self.out(f"line {number}: {error}")
                return
            rows.append(row)
        if not rows:
            raise CommandError("no rows")
        self.names[name] = Matrix(rows)

    def do_drop(self, name):
        self.require_known(name)
        del self.names[name]

    def do_list(self):
        for name in sorted(self.names):
            value = self.names[name]
            text = kind_of(value) if isinstance(value, Matrix) else value
            self.out(f"{name}: {text}")
        if not self.names:
            self.out("nothing known")

    # -- linear algebra ------------------------------------------------------

    def do_reduce(self, name):
        matrix, = self.matrix_of(name)
        reduction = reduce_rows(matrix.rows)
        for step in reduction.steps:
            self.out(step)
        self.out(f"{len(reduction.steps)} steps")
        self.print_matrix(Matrix(reduction.rows))

    def do_solve(self, name_a, name_b):
        a, b = self.matrix_of(name_a, name_b)
        if b.width != 1 or b.height != a.height:
            raise CommandError(
                f"{name_b} is {kind_of(b)}, not {a.height}x1")
        solution = solve_system(a.rows, b.entries())
        if solution is None:
            self.out("no solution")
            return
        rows, pivots = solution
        free = [c for c in range(a.width) if c not in pivots]
        row_of = dict(zip(pivots, rows))
        for column in range(a.width):
            unknown = f"x{column + 1}"
            if column not in row_of:
                self.out(f"{unknown} is free")
                continue
            row = row_of[column]
            parts = [(row[-1], "")] + [(-row[c], f"x{c + 1}") for c in free]
            self.out(f"{unknown} = {format_sum(parts)}")

    def do_kernel(self, name):
        matrix, = self.matrix_of(name)
        vectors = kernel_vectors(matrix)
        self.out(f"dimension {len(vectors)}")
        for vector in vectors:
            self.out(format_vector(vector))

    def do_factor(self, name):
        matrix = self.square_matrix(name)
        n = matrix.height
        upper = [list(row) for row in matrix.rows]
        lower = identity(n).rows
        order = list(range(1, n + 1))
        for c in range(n):
            found = next((k for k in range(c, n) if upper[k][c]), None)
            if found is None:
                raise CommandError(f"{name} has no inverse")
            if found != c:
                upper[c], upper[found] = upper[found], upper[c]
                order[c], order[found] = order[found], order[c]
                # Only the multiples found so far move with their rows.
                lower[c][:c], lower[found][:c] = lower[found][:c], lower[c][:c]
            for i in range(c + 1, n):
                multiple = upper[i][c] / upper[c][c]
                lower[i][c] = multiple
                upper[i] = [x - multiple * y
                            for x, y in zip(upper[i], upper[c])]
        self.out("rows " + " ".join(map(str, order)))
        self.out("lower")
        self.print_matrix(Matrix(lower))
        self.out("upper")
        self.print_matrix(Matrix(upper))

    def do_eigen(self, name):
        matrix = self.square_matrix(name)
        rest = characteristic_polynomial(matrix)
        self.out(f"polynomial {format_polynomial(rest)}")
        for value in range(-999, 1000):
            times = 0
            while len(rest) > 1:
                quotient = divide_out(rest, value)
                if quotient is None:
                    break
                rest = quotient
                times += 1
            if times:
                shifted = matrix.combine(
                    identity(matrix.height).map(lambda x: x * value),
                    lambda a, b: a - b)
                vectors = " ".join(map(format_vector, kernel_vectors(shifted)))
                self.out(f"value {value}, {times} times: {vectors}")
        if len(rest) > 1:
            self.out(f"rest {format_polynomial(rest)}")

    def do_express(self, *names):
        target, *others = self.matrix_of(*names)
        for name, other in zip(names[1:], others):
            if kind_of(other) != kind_of(target):
                raise CommandError(
                    f"{name} is {kind_of(other)}, not {kind_of(target)}")
        rows = [list(row) for row in zip(*(m.entries() for m in others))]
        solution = solve_system(rows, target.entries())
        if solution is None:
            self.out("not possible")
            return
        factors = [Fraction(0)] * len(others)
        for row, pivot in zip(*solution):
            factors[pivot] = row[-1]
        self.out(f"{names[0]} = {format_sum(zip(factors, names[1:]))}")

    def do_orbit(self, name_a, name_v):
        a, v = self.matrix_of(name_a, name_v)
        self.require_square(name_a, a)
        if v.width != 1 or v.height != a.height:
            raise CommandError(
                f"{name_v} is {kind_of(v)}, not {a.height}x1")
        seen = {v: 0}
        for step in range(1, 101):
            v = a.times(v)
            if v in seen:
                self.out(f"back after {step} steps to step {seen[v]}: "
                         f"{format_vector(v.entries())}")
                return
            seen[v] = step
        self.out("never back in 100 steps")

    def do_traits(self, name):
        m, = self.matrix_of(name)
        words = [f"{name}: {kind_of(m)}", f"rank {rank(m)}"]
        if m.is_square:
            n = m.height
            cells = [(i, j, m.rows[i][j]) for i in range(n) for j in range(n)]
            flipped = m.transposed()
            candidates = [
                ("square", True),
                ("symmetric", flipped == m),
                ("skew", flipped == m.map(lambda x: -x)),
                ("diagonal", all(i == j or not x for i, j, x in cells)),
                ("upper", all(i <= j or not x for i, j, x in cells)),
                ("lower", all(i >= j or not x for i, j, x in cells)),
                ("invertible", rank(m) == n),
                ("orthogonal", m.times(flipped) == identity(n)),
                ("idempotent", m.times(m) == m),
                ("nilpotent", power(m, n).is_zero()),
            ]
            words += [word for word, right in candidates if right]
        if all(x >= 0 for x in m.entries()) and all(sum(r) == 1 for r in m.rows):
            words.append("stochastic")
        self.out(", ".join(words))

    def do_chain(self, *names):
        matrices = self.matrix_of(*names)
        for i in range(len(names) - 1):
            left, right = matrices[i], matrices[i + 1]
            if left.width != right.height:
                raise CommandError(
                    f"{names[i]} is {kind_of(left)} and "
                    f"{names[i + 1]} is {kind_of(right)}")
        sizes = [matrices[0].height] + [m.width for m in matrices]
        best, split = cheapest_order(sizes)

        def text(i, j, outer=False):
            if i == j:
                return names[i]
            k = split[i][j]
            product = f"{text(i, k)} * {text(k + 1, j)}"
            return product if outer else f"({product})"

        straight = sum(sizes[0] * sizes[i] * sizes[i + 1]
                       for i in range(1, len(names)))
        self.out(text(0, len(names) - 1, outer=True))
        self.out(f"{best} multiplications instead of {straight}")


def meaningful_lines(lines):
    """(number, line) for all lines that are not blank or comments."""
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            yield number, line


def read_block(source):
    """The lines up to `end`, and whether `end` was found."""
    body = []
    for number, line in source:
        if line.strip() == "end":
            return body, True
        body.append((number, line))
    return body, False


def run(lines, out):
    calculator = Calculator(out)
    source = meaningful_lines(lines)
    for number, line in source:
        word, *fields = line.split()
        try:
            if word == "matrix":
                body, ended = read_block(source)
                check_name_fields(word, fields)
                if not ended:
                    raise CommandError("matrix without end")
                calculator.define_matrix(fields[0], body)
            elif word in ("let", "print"):
                getattr(calculator, "do_" + word)(line, fields)
            elif word in NAME_COMMANDS:
                check_name_fields(word, fields)
                getattr(calculator, "do_" + word)(*fields)
            else:
                raise CommandError(f"unknown command {word}")
        except CommandError as error:
            out(f"line {number}: {error}")


def main():
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    lines = sys.stdin.read().split("\n")
    run([line.rstrip("\r") for line in lines], print)


if __name__ == "__main__":
    main()
