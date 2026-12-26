#!/usr/bin/env python3
"""Calculate exactly with matrices of fractions.

Reads commands from standard input and prints the results.  The program has these parts:

  * Matrix and the linear algebra on it (reduced row form, factors, polynomials, ...)
  * formatting of numbers, matrices, vectors and sums
  * expressions: tokens, a parser that builds a tree of nodes, and an Evaluator
  * Interpreter: checks the command lines, carries them out and collects the output

A value is a Fraction or a Matrix.
"""

import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

MAX_SIZE = 12
MAX_DIGITS = 12
MAX_EXPONENT = 100
NUMBER_LIMIT = 10**40
MAX_EIGENVALUE = 999
MAX_ORBIT_STEPS = 100

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")


class CommandError(Exception):
    """A mistake in the input; its text is the message to print.

    The line is that of the command if none is given.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------- matrices


class Matrix:
    """An unchangeable matrix of Fractions."""

    def __init__(self, rows):
        self.rows = tuple(tuple(row) for row in rows)
        self.height = len(self.rows)
        self.width = len(self.rows[0])

    @classmethod
    def identity(cls, size):
        return cls([[Fraction(i == j) for j in range(size)] for i in range(size)])

    @classmethod
    def zero(cls, height, width):
        return cls([[Fraction(0)] * width] * height)

    @classmethod
    def column(cls, entries):
        return cls([[entry] for entry in entries])

    def __eq__(self, other):
        return isinstance(other, Matrix) and self.rows == other.rows

    def __hash__(self):
        return hash(self.rows)

    def __neg__(self):
        return self.map(lambda entry: -entry)

    def __add__(self, other):
        return Matrix([map(Fraction.__add__, *pair) for pair in zip(self.rows, other.rows)])

    def __sub__(self, other):
        return self + -other

    def __matmul__(self, other):
        columns = other.columns()
        return Matrix(
            [[sum(map(Fraction.__mul__, row, col), Fraction(0)) for col in columns]
             for row in self.rows]
        )

    def map(self, function):
        return Matrix([map(function, row) for row in self.rows])

    def scaled(self, factor):
        return self.map(lambda entry: entry * factor)

    def columns(self):
        return list(zip(*self.rows))

    def transposed(self):
        return Matrix(self.columns())

    def entries(self):
        return [entry for row in self.rows for entry in row]

    def is_square(self):
        return self.height == self.width

    def trace(self):
        return sum((self.rows[i][i] for i in range(self.height)), Fraction(0))

    def power(self, exponent):
        """The power for an exponent of 0 or more."""
        result = Matrix.identity(self.height)
        square = self
        while exponent:
            if exponent & 1:
                result = result @ square
            exponent >>= 1
            if exponent:
                square = square @ square
        return result

    def kind(self):
        return f"{self.height}x{self.width}"


def beside(left, right):
    return Matrix([a + b for a, b in zip(left.rows, right.rows)])


def kind_of(value):
    return value.kind() if isinstance(value, Matrix) else "number"


# ---------------------------------------------------------------- linear algebra


@dataclass
class Reduction:
    """The reduced row form of a matrix and how it was reached."""

    rows: list
    main_columns: list  # main_columns[i] is the column in which row i was found
    steps: list  # the steps as text


def reduce_rows(matrix):
    rows = [list(row) for row in matrix.rows]
    main_columns = []
    steps = []
    for column in range(matrix.width):
        place = len(main_columns)
        if place == len(rows):
            break
        found = find_row(rows, place, column)
        if found is None:
            continue
        if found != place:
            rows[place], rows[found] = rows[found], rows[place]
            steps.append(f"swap rows {place + 1} and {found + 1}")
        if rows[place][column] != 1:
            factor = 1 / rows[place][column]
            rows[place] = [entry * factor for entry in rows[place]]
            steps.append(f"row {place + 1} * {factor}")
        for i, row in enumerate(rows):
            if i != place and row[column] != 0:
                factor = row[column]
                subtract_row(rows, i, factor, place)
                sign = "-" if factor > 0 else "+"
                times = "" if abs(factor) == 1 else f"{abs(factor)} * "
                steps.append(f"row {i + 1} {sign} {times}row {place + 1}")
        main_columns.append(column)
    return Reduction(rows, main_columns, steps)


def find_row(rows, first, column):
    """The first row from index first on without a 0 in the column, or None."""
    for i in range(first, len(rows)):
        if rows[i][column] != 0:
            return i
    return None


def subtract_row(rows, target, factor, source):
    rows[target] = [a - factor * b for a, b in zip(rows[target], rows[source])]


def rank(matrix):
    return len(reduce_rows(matrix).main_columns)


def inverse(matrix):
    """The inverse of a square matrix, or None."""
    size = matrix.height
    reduction = reduce_rows(beside(matrix, Matrix.identity(size)))
    if reduction.main_columns != list(range(size)):
        return None
    return Matrix([row[size:] for row in reduction.rows])


@dataclass
class Factors:
    order: list  # indexes of the original rows
    lower: Matrix
    upper: Matrix
    swaps: int


def factorize(matrix):
    """Factors with lower * upper equal to the reordered square matrix, or None."""
    size = matrix.height
    rows = [list(row) for row in matrix.rows]
    order = list(range(size))
    multiples = [[] for _ in range(size)]  # for every row those of the columns done so far
    swaps = 0
    for column in range(size):
        found = find_row(rows, column, column)
        if found is None:
            return None
        if found != column:
            swaps += 1
            for table in (rows, order, multiples):
                table[column], table[found] = table[found], table[column]
        for i in range(column + 1, size):
            factor = rows[i][column] / rows[column][column]
            multiples[i].append(factor)
            subtract_row(rows, i, factor, column)
    lower = [
        multiples[i] + [Fraction(1)] + [Fraction(0)] * (size - i - 1) for i in range(size)
    ]
    return Factors(order, Matrix(lower), Matrix(rows), swaps)


def determinant(matrix):
    factors = factorize(matrix)
    if factors is None:
        return Fraction(0)
    result = Fraction((-1) ** factors.swaps)
    for i in range(matrix.height):
        result *= factors.upper.rows[i][i]
    return result


def kernel(matrix):
    """The vectors that solve matrix * x = 0, one for each column that is not a main one."""
    reduction = reduce_rows(matrix)
    vectors = []
    for free in range(matrix.width):
        if free in reduction.main_columns:
            continue
        vector = [Fraction(0)] * matrix.width
        vector[free] = Fraction(1)
        for row, column in zip(reduction.rows, reduction.main_columns):
            vector[column] = -row[free]
        vectors.append(vector)
    return vectors


def whole_vector(vector):
    """The multiple with whole entries without a common divisor, the first one positive."""
    scale = lcm(*(entry.denominator for entry in vector))
    whole = [int(entry * scale) for entry in vector]
    divisor = gcd(*whole)
    if next(entry for entry in whole if entry) < 0:
        divisor = -divisor
    return [entry // divisor for entry in whole]


@dataclass
class Solution:
    """The solution of a system: main unknowns expressed by the free ones."""

    unknowns: int
    constants: dict  # main unknown -> constant part
    free_factors: dict  # main unknown -> {free unknown -> factor}


def solve_system(matrix, right):
    """Solve matrix * x = right, with right of one column; None if there is no solution."""
    reduction = reduce_rows(beside(matrix, right))
    width = matrix.width
    if width in reduction.main_columns:
        return None
    free = [column for column in range(width) if column not in reduction.main_columns]
    constants, free_factors = {}, {}
    for row, column in zip(reduction.rows, reduction.main_columns):
        constants[column] = row[width]
        free_factors[column] = {other: -row[other] for other in free}
    return Solution(width, constants, free_factors)


def characteristic_polynomial(matrix):
    """The factors of det(x * id - matrix) from the highest power down (Faddeev-LeVerrier)."""
    size = matrix.height
    identity = Matrix.identity(size)
    polynomial = [Fraction(1)]
    helper = identity
    for k in range(1, size + 1):
        product = matrix @ helper
        factor = -product.trace() / k
        polynomial.append(factor)
        helper = product + identity.scaled(factor)
    return polynomial


def divide_by_root(polynomial, root):
    """Divide by (x - root); return the quotient and the remainder."""
    quotient = []
    value = Fraction(0)
    for factor in polynomial:
        value = value * root + factor
        quotient.append(value)
    remainder = quotient.pop()
    return quotient, remainder


def split_whole_roots(polynomial):
    """Divide by all whole roots in range; return pairs (root, times) and what is left."""
    roots = []
    for root in range(-MAX_EIGENVALUE, MAX_EIGENVALUE + 1):
        times = 0
        while len(polynomial) > 1:
            quotient, remainder = divide_by_root(polynomial, root)
            if remainder != 0:
                break
            polynomial = quotient
            times += 1
        if times:
            roots.append((root, times))
    return roots, polynomial


def matrix_traits(matrix):
    """The words that describe the matrix, in the order in which they are printed."""
    traits = []
    if matrix.is_square():
        size = matrix.height
        identity = Matrix.identity(size)
        transposed = matrix.transposed()
        off_diagonal = [
            (i, j) for i in range(size) for j in range(size) if i != j and matrix.rows[i][j]
        ]
        upper = all(i < j for i, j in off_diagonal)
        lower = all(i > j for i, j in off_diagonal)
        nilpotent = not any(characteristic_polynomial(matrix)[1:])
        checks = [
            ("square", True),
            ("symmetric", transposed == matrix),
            ("skew", transposed == -matrix),
            ("diagonal", not off_diagonal),
            ("upper", upper),
            ("lower", lower),
            ("invertible", determinant(matrix) != 0),
            ("orthogonal", matrix @ transposed == identity),
            ("idempotent", matrix @ matrix == matrix),
            ("nilpotent", nilpotent),
        ]
        traits = [word for word, holds in checks if holds]
    if min(matrix.entries()) >= 0 and all(sum(row) == 1 for row in matrix.rows):
        traits.append("stochastic")
    return traits


def cheapest_chain(sizes):
    """Best order for the product of matrices, number i being sizes[i] x sizes[i + 1].

    Returns the costs and the places of the last multiplication for every part (first, last)
    of the chain; the place is the last matrix of the left factor, as far left as possible.
    """
    count = len(sizes) - 1
    costs = {(i, i): 0 for i in range(count)}
    splits = {}
    for length in range(2, count + 1):
        for first in range(count - length + 1):
            last = first + length - 1
            costs[first, last], splits[first, last] = min(
                (
                    costs[first, split]
                    + costs[split + 1, last]
                    + sizes[first] * sizes[split + 1] * sizes[last + 1],
                    split,
                )
                for split in range(first, last)
            )
    return costs, splits


# ---------------------------------------------------------------- formatting


def format_matrix(matrix):
    """The lines of the matrix with every column as wide as its longest entry."""
    texts = [[str(entry) for entry in row] for row in matrix.rows]
    widths = [max(map(len, column)) for column in zip(*texts)]
    return ["  ".join(text.rjust(width) for text, width in zip(row, widths)) for row in texts]


def format_value(value):
    return format_matrix(value) if isinstance(value, Matrix) else [str(value)]


def format_vector(vector):
    return f"({', '.join(map(str, vector))})"


def format_sum(parts):
    """The sum of pairs (factor, word); the word is empty for a constant part."""
    text = ""
    for factor, word in parts:
        if factor == 0:
            continue
        size = abs(factor)
        if not word:
            part = str(size)
        elif size == 1:
            part = word
        else:
            part = f"{size} * {word}"
        if text:
            text += (" - " if factor < 0 else " + ") + part
        else:
            text = ("-" if factor < 0 else "") + part
    return text or "0"


def format_polynomial(polynomial):
    degree = len(polynomial) - 1
    words = [f"x^{power}" for power in range(degree, 1, -1)] + ["x", ""][-(degree + 1):]
    return format_sum(zip(polynomial, words))


def format_chain(names, splits, first, last):
    """The product of the matrices first to last, without parentheses around the whole."""
    if first == last:
        return names[first]
    split = splits[first, last]
    factors = []
    for start, end in ((first, split), (split + 1, last)):
        text = format_chain(names, splits, start, end)
        factors.append(text if start == end else f"({text})")
    return " * ".join(factors)


# ---------------------------------------------------------------- functions of expressions


def whole_number(value, highest):
    """The value as an int if it is a whole number from 1 to highest, else None."""
    if value.denominator == 1 and 1 <= value <= highest:
        return int(value)
    return None


def function_inverse(matrix):
    result = inverse(matrix)
    if result is None:
        raise CommandError("matrix has no inverse")
    return result


def function_minor(matrix, row, column):
    if matrix.height == 1 or matrix.width == 1:
        raise CommandError(f"minor cannot take {matrix.kind()}")
    rows = matrix.rows[: row - 1] + matrix.rows[row:]
    return Matrix([entries[: column - 1] + entries[column:] for entries in rows])


def function_beside(left, right):
    if left.height != right.height:
        raise CommandError(f"beside cannot take {left.kind()} and {right.kind()}")
    return beside(left, right)


def function_below(top, bottom):
    if top.width != bottom.width:
        raise CommandError(f"below cannot take {top.kind()} and {bottom.kind()}")
    return Matrix(top.rows + bottom.rows)


# What a function takes, one word for each value:
#   matrix, square  a matrix, a square matrix
#   size            a whole number from 1 to 12
#   row, column     the number of a row or column of the matrix before it
FUNCTIONS = {
    "det": (determinant, ("square",)),
    "trace": (Matrix.trace, ("square",)),
    "inv": (function_inverse, ("square",)),
    "rank": (lambda matrix: Fraction(rank(matrix)), ("matrix",)),
    "sum": (lambda matrix: sum(matrix.entries(), Fraction(0)), ("matrix",)),
    "id": (Matrix.identity, ("size",)),
    "zero": (Matrix.zero, ("size", "size")),
    "row": (lambda matrix, row: Matrix([matrix.rows[row - 1]]), ("matrix", "row")),
    "col": (
        lambda matrix, column: Matrix.column(matrix.columns()[column - 1]),
        ("matrix", "column"),
    ),
    "minor": (function_minor, ("matrix", "row", "column")),
    "beside": (function_beside, ("matrix", "matrix")),
    "below": (function_below, ("matrix", "matrix")),
}


def call_function(name, values):
    function, wanted = FUNCTIONS[name]
    arguments = []
    for value, role in zip(values, wanted):
        needs_matrix = role in ("matrix", "square")
        is_matrix = isinstance(value, Matrix)
        if is_matrix != needs_matrix or (role == "square" and not value.is_square()):
            raise CommandError(f"{name} cannot take {kind_of(value)}")
        if not is_matrix:
            highest = {
                "size": lambda: MAX_SIZE,
                "row": lambda: values[0].height,
                "column": lambda: values[0].width,
            }[role]()
            number = whole_number(value, highest)
            if number is None:
                raise CommandError(f"{name} cannot take {value}")
            value = number
        arguments.append(value)
    return function(*arguments)


# ---------------------------------------------------------------- tokens


@dataclass(frozen=True)
class Token:
    kind: str  # "number", "name", "function", "end" or the symbol itself
    text: str
    column: int


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+|[-+*/^'(),;\[\]]")


def word_kind(word, column):
    if re.fullmatch("[0-9]+", word):
        if len(word) > MAX_DIGITS:
            raise CommandError(f"column {column}: number too long")
        return "number"
    if word in FUNCTIONS:
        return "function"
    if NAME_PATTERN.fullmatch(word):
        return "name"
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    """Cut the line from index start on into tokens; the last one has the kind "end"."""
    tokens = []
    end = len(line.rstrip(" "))
    position = start
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        column = position + 1
        match = TOKEN_PATTERN.match(line, position)
        if match is None:
            raise CommandError(f"column {column}: unexpected character {line[position]}")
        text = match.group()
        kind = word_kind(text, column) if text[0].isalnum() or text[0] == "_" else text
        tokens.append(Token(kind, text, column))
        position = match.end()
    tokens.append(Token("end", "end", end + 1))
    return tokens


# ---------------------------------------------------------------- expressions


@dataclass(frozen=True)
class Number:
    value: Fraction


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Call:
    function: str
    arguments: list


@dataclass(frozen=True)
class Table:
    """A matrix written as [...; ...]."""

    rows: list


@dataclass(frozen=True)
class Transpose:
    operand: object


@dataclass(frozen=True)
class Power:
    base: object
    exponent: int


@dataclass(frozen=True)
class Negative:
    operand: object


@dataclass(frozen=True)
class Binary:
    operator: str
    left: object
    right: object


class Parser:
    """Recursive descent with one method for each level of binding."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.wrong_calls = []  # (column, message) of calls with a wrong number of values

    @property
    def kind(self):
        return self.tokens[self.position].kind

    def advance(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def expect(self, kind):
        if self.kind != kind:
            token = self.tokens[self.position]
            raise CommandError(f"column {token.column}: unexpected {token.text}")
        return self.advance()

    def parse(self):
        tree = self.expression()
        self.expect("end")
        if self.wrong_calls:
            column, message = min(self.wrong_calls)
            raise CommandError(f"column {column}: {message}")
        return tree

    def expression(self):
        return self.binary(("+", "-"), self.product)

    def product(self):
        return self.binary(("*", "/"), self.signed)

    def binary(self, operators, parse_operand):
        left = parse_operand()
        while self.kind in operators:
            operator = self.advance().kind
            left = Binary(operator, left, parse_operand())
        return left

    def signed(self):
        if self.kind == "-":
            self.advance()
            return Negative(self.signed())
        return self.power()

    def power(self):
        base = self.primary()
        while self.kind == "'":
            self.advance()
            base = Transpose(base)
        if self.kind != "^":
            return base
        self.advance()
        sign = 1
        if self.kind == "-":
            self.advance()
            sign = -1
        return Power(base, sign * int(self.expect("number").text))

    def primary(self):
        if self.kind == "number":
            return Number(Fraction(int(self.advance().text)))
        if self.kind == "function":
            return self.call()
        if self.kind == "(":
            self.advance()
            inner = self.expression()
            self.expect(")")
            return inner
        if self.kind == "[":
            self.advance()
            rows = self.separated(";", lambda: self.separated(",", self.expression))
            self.expect("]")
            return Table(rows)
        return Name(self.expect("name").text)

    def call(self):
        token = self.advance()
        self.expect("(")
        arguments = self.separated(",", self.expression)
        self.expect(")")
        count = len(FUNCTIONS[token.text][1])
        if len(arguments) != count:
            self.wrong_calls.append((token.column, f"{token.text} takes {count} values"))
        return Call(token.text, arguments)

    def separated(self, separator, parse_item):
        items = [parse_item()]
        while self.kind == separator:
            self.advance()
            items.append(parse_item())
        return items


class Evaluator:
    """Calculates the value of a tree, with the values of the names given."""

    def __init__(self, values):
        self.values = values

    def evaluate(self, node):
        if isinstance(node, Number):
            return node.value
        if isinstance(node, Name):
            if node.name not in self.values:
                raise CommandError(f"{node.name} is not known")
            return self.values[node.name]
        if isinstance(node, Negative):
            return -self.evaluate(node.operand)
        if isinstance(node, Transpose):
            return self.transpose(self.evaluate(node.operand))
        return self.check_limits(self.calculate(node))

    def calculate(self, node):
        """The value of an operation whose result still has to be checked for its size."""
        if isinstance(node, Binary):
            return binary(node.operator, self.evaluate(node.left), self.evaluate(node.right))
        if isinstance(node, Power):
            return power(self.evaluate(node.base), node.exponent)
        if isinstance(node, Call):
            return call_function(node.function, [self.evaluate(a) for a in node.arguments])
        return self.table(node.rows)

    @staticmethod
    def transpose(value):
        if not isinstance(value, Matrix):
            raise CommandError("' cannot take number")
        return value.transposed()

    def table(self, nodes):
        rows = []
        for row_nodes in nodes:
            row = []
            for node in row_nodes:
                value = self.evaluate(node)
                if isinstance(value, Matrix):
                    raise CommandError(f"[] cannot take {value.kind()}")
                row.append(value)
            rows.append(row)
            if len(row) != len(rows[0]):
                raise CommandError(
                    f"row {len(rows)} has {len(row)} entries instead of {len(rows[0])}"
                )
        return Matrix(rows)

    @staticmethod
    def check_limits(value):
        numbers = value.entries() if isinstance(value, Matrix) else [value]
        for number in numbers:
            if abs(number.numerator) >= NUMBER_LIMIT or number.denominator >= NUMBER_LIMIT:
                raise CommandError("number too large")
        if isinstance(value, Matrix) and max(value.height, value.width) > MAX_SIZE:
            raise CommandError("matrix too large")
        return value


def binary(operator, left, right):
    left_is_matrix = isinstance(left, Matrix)
    right_is_matrix = isinstance(right, Matrix)
    if operator == "/" and not right_is_matrix:
        if right == 0:
            raise CommandError("division by zero")
        return left.scaled(1 / right) if left_is_matrix else left / right
    if operator == "*":
        if left_is_matrix and right_is_matrix:
            if left.width == right.height:
                return left @ right
        elif left_is_matrix:
            return left.scaled(right)
        elif right_is_matrix:
            return right.scaled(left)
        else:
            return left * right
    if operator in "+-" and kind_of(left) == kind_of(right):
        return left + right if operator == "+" else left - right
    raise CommandError(f"{operator} cannot take {kind_of(left)} and {kind_of(right)}")


def power(base, exponent):
    is_matrix = isinstance(base, Matrix)
    if is_matrix and not base.is_square():
        raise CommandError(f"^ cannot take {base.kind()}")
    if abs(exponent) > MAX_EXPONENT:
        raise CommandError("exponent too large")
    if not is_matrix:
        if base == 0 and exponent < 0:
            raise CommandError("division by zero")
        return base**exponent
    if exponent < 0:
        base = function_inverse(base)
    return base.power(abs(exponent))


# ---------------------------------------------------------------- input


class LineReader:
    """The numbered lines of the input that are neither blank nor comments."""

    def __init__(self, text):
        self.lines = [
            (number, line)
            for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")
        ]
        self.position = 0

    def next_line(self):
        """The next pair (number, line), or None at the end."""
        if self.position == len(self.lines):
            return None
        self.position += 1
        return self.lines[self.position - 1]

    def read_block(self):
        """The pairs up to the line with end, or None if there is no such line.

        In both cases the block has been read afterwards.
        """
        block = []
        while (entry := self.next_line()) is not None:
            if entry[1].split() == ["end"]:
                return block
            block.append(entry)
        return None


def parse_entry(text):
    """A whole number or fraction in a matrix block, or None if its form is wrong."""
    match = re.fullmatch(r"(-?[0-9]{1,12})(?:/([0-9]{1,12}))?", text)
    if match is None:
        return None
    denominator = int(match.group(2) or 1)
    return Fraction(int(match.group(1)), denominator) if denominator else None


def parse_block(lines):
    """The matrix whose rows are the lines, given as pairs (number, line)."""
    rows = []
    for number, line in lines:
        row = []
        for text in line.split():
            entry = parse_entry(text)
            if entry is None:
                raise CommandError(f"bad entry {text}", number)
            row.append(entry)
        if len(row) > MAX_SIZE:
            raise CommandError(f"more than {MAX_SIZE} entries", number)
        if rows and len(row) != len(rows[0]):
            raise CommandError(f"{len(row)} entries instead of {len(rows[0])}", number)
        if len(rows) == MAX_SIZE:
            raise CommandError(f"more than {MAX_SIZE} rows", number)
        rows.append(row)
    if not rows:
        raise CommandError("no rows")
    return Matrix(rows)


# ---------------------------------------------------------------- commands


def check_names(fields):
    for field in fields:
        if NAME_PATTERN.fullmatch(field) is None or field in FUNCTIONS:
            raise CommandError(f"bad field {field}")


def check_field_count(fields, low, high):
    if not low <= len(fields) <= high:
        raise CommandError("wrong number of fields")


class Interpreter:
    """Carries out command lines; every command returns the lines to print."""

    def __init__(self, reader):
        self.reader = reader
        self.values = {}
        # Commands with NAMEs only: the method and the lowest and highest number of NAMEs.
        # Those in matrix_commands get matrices, as pairs (name, matrix).
        self.name_commands = {
            "drop": (self.drop, 1, 1),
            "list": (self.list_values, 0, 0),
        }
        self.matrix_commands = {
            "reduce": (self.reduce, 1, 1),
            "solve": (self.solve, 2, 2),
            "kernel": (self.kernel, 1, 1),
            "factor": (self.factor, 1, 1),
            "eigen": (self.eigen, 1, 1),
            "express": (self.express, 2, 13),
            "orbit": (self.orbit, 2, 2),
            "traits": (self.traits, 1, 1),
            "chain": (self.chain, 2, 20),
        }

    def run(self):
        """Carry out all lines and yield the lines of the output."""
        while (entry := self.reader.next_line()) is not None:
            number, line = entry
            try:
                yield from self.execute(line)
            except CommandError as error:
                yield f"line {error.line or number}: {error}"

    def execute(self, line):
        word, *fields = line.split()
        if word == "matrix":
            return self.matrix(fields)
        if word == "let":
            return self.let(line, fields)
        if word == "print":
            return self.print(line, fields)
        if word in self.name_commands:
            command, low, high = self.name_commands[word]
            check_field_count(fields, low, high)
            check_names(fields)
            return command(*fields)
        if word in self.matrix_commands:
            command, low, high = self.matrix_commands[word]
            check_field_count(fields, low, high)
            check_names(fields)
            return command(*[(name, self.known_matrix(name)) for name in fields])
        raise CommandError(f"unknown command {word}")

    def known_value(self, name):
        if name not in self.values:
            raise CommandError(f"{name} is not known")
        return self.values[name]

    def known_matrix(self, name):
        value = self.known_value(name)
        if not isinstance(value, Matrix):
            raise CommandError(f"{name} is a number")
        return value

    # Values

    def matrix(self, fields):
        block = self.reader.read_block()
        check_field_count(fields, 1, 1)
        check_names(fields)
        if block is None:
            raise CommandError("matrix without end")
        self.values[fields[0]] = parse_block(block)
        return []

    def let(self, line, fields):
        check_field_count(fields, 3, len(fields))
        name, equals = fields[:2]
        check_names([name])
        if equals != "=":
            raise CommandError(f"bad field {equals}")
        self.values[name] = self.calculate(line, line.index("=") + 1)
        return []

    def print(self, line, fields):
        check_field_count(fields, 1, len(fields))
        return format_value(self.calculate(line, line.index("print") + len("print")))

    def calculate(self, line, start):
        """The value of the expression that begins at this index of the line."""
        tree = Parser(tokenize(line, start)).parse()
        return Evaluator(self.values).evaluate(tree)

    def drop(self, name):
        self.known_value(name)
        del self.values[name]
        return []

    def list_values(self):
        lines = []
        for name, value in sorted(self.values.items(), key=lambda item: item[0]):
            text = value.kind() if isinstance(value, Matrix) else str(value)
            lines.append(f"{name}: {text}")
        return lines or ["nothing known"]

    # Commands on matrices; every argument is a pair (name, matrix)

    @staticmethod
    def check_square(name, matrix):
        if not matrix.is_square():
            raise CommandError(f"{name} is {matrix.kind()}, not square")

    @staticmethod
    def check_column(name, matrix, height):
        if matrix.height != height or matrix.width != 1:
            raise CommandError(f"{name} is {matrix.kind()}, not {height}x1")

    def reduce(self, named):
        reduction = reduce_rows(named[1])
        steps = reduction.steps
        return steps + [f"{len(steps)} steps"] + format_matrix(Matrix(reduction.rows))

    def solve(self, named, named_right):
        matrix = named[1]
        self.check_column(*named_right, matrix.height)
        solution = solve_system(matrix, named_right[1])
        if solution is None:
            return ["no solution"]
        lines = []
        for unknown in range(solution.unknowns):
            if unknown in solution.constants:
                parts = [(solution.constants[unknown], "")]
                for free, factor in solution.free_factors[unknown].items():
                    parts.append((factor, f"x{free + 1}"))
                lines.append(f"x{unknown + 1} = {format_sum(parts)}")
            else:
                lines.append(f"x{unknown + 1} is free")
        return lines

    def kernel(self, named):
        vectors = kernel(named[1])
        lines = [format_vector(whole_vector(vector)) for vector in vectors]
        return [f"dimension {len(vectors)}"] + lines

    def factor(self, named):
        self.check_square(*named)
        name, matrix = named
        factors = factorize(matrix)
        if factors is None:
            raise CommandError(f"{name} has no inverse")
        order = " ".join(str(index + 1) for index in factors.order)
        return [
            f"rows {order}",
            "lower",
            *format_matrix(factors.lower),
            "upper",
            *format_matrix(factors.upper),
        ]

    def eigen(self, named):
        self.check_square(*named)
        matrix = named[1]
        polynomial = characteristic_polynomial(matrix)
        lines = [f"polynomial {format_polynomial(polynomial)}"]
        roots, rest = split_whole_roots(polynomial)
        identity = Matrix.identity(matrix.height)
        for root, times in roots:
            vectors = kernel(matrix - identity.scaled(Fraction(root)))
            texts = " ".join(format_vector(whole_vector(vector)) for vector in vectors)
            lines.append(f"value {root}, {times} times: {texts}")
        if len(rest) > 1:
            lines.append(f"rest {format_polynomial(rest)}")
        return lines

    def express(self, named, *others):
        name, matrix = named
        for other_name, other in others:
            if other.kind() != matrix.kind():
                raise CommandError(f"{other_name} is {other.kind()}, not {matrix.kind()}")
        system = Matrix([other.entries() for _, other in others]).transposed()
        solution = solve_system(system, Matrix.column(matrix.entries()))
        if solution is None:
            return ["not possible"]
        parts = [
            (solution.constants.get(index, 0), other_name)
            for index, (other_name, _) in enumerate(others)
        ]
        return [f"{name} = {format_sum(parts)}"]

    def orbit(self, named, named_vector):
        self.check_square(*named)
        matrix = named[1]
        self.check_column(*named_vector, matrix.height)
        vector = named_vector[1]
        first_steps = {vector: 0}
        for step in range(1, MAX_ORBIT_STEPS + 1):
            vector = matrix @ vector
            if vector in first_steps:
                text = format_vector(vector.entries())
                return [f"back after {step} steps to step {first_steps[vector]}: {text}"]
            first_steps[vector] = step
        return [f"never back in {MAX_ORBIT_STEPS} steps"]

    def traits(self, named):
        name, matrix = named
        start = f"{name}: {matrix.kind()}, rank {rank(matrix)}"
        return [", ".join([start, *matrix_traits(matrix)])]

    def chain(self, *named):
        for (left_name, left), (right_name, right) in zip(named, named[1:]):
            if left.width != right.height:
                raise CommandError(
                    f"{left_name} is {left.kind()} and {right_name} is {right.kind()}"
                )
        sizes = [named[0][1].height] + [matrix.width for _, matrix in named]
        costs, splits = cheapest_chain(sizes)
        last = len(named) - 1
        product = format_chain([name for name, _ in named], splits, 0, last)
        left_to_right = sum(sizes[0] * a * b for a, b in zip(sizes[1:], sizes[2:]))
        return [product, f"{costs[0, last]} multiplications instead of {left_to_right}"]


def main():
    sys.setrecursionlimit(20000)  # nested parentheses
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    for text in Interpreter(LineReader(sys.stdin.read())).run():
        print(text)


if __name__ == "__main__":
    main()
