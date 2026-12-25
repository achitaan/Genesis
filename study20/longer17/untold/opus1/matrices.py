"""An exact calculator for matrices of fractions.

Reads commands from stdin and prints the answers.  The program has these parts:

  * linear algebra on matrices, which are tuples of rows of Fractions
  * formatting of values, sums and vectors
  * expressions: tokens, parser, syntax tree and the functions
  * the commands

A value is either a Fraction (a number) or a matrix.
"""

import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

LARGEST_SIZE = 12
LARGEST_EXPONENT = 100
NUMBER_LIMIT = 10**40
MAX_DIGITS = 12
EIGENVALUE_RANGE = range(-999, 1000)
ORBIT_STEPS = 100


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print.

    `line` is the number of the line at fault if it is not that of the command.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------------------
# Linear algebra


def is_matrix(value):
    return isinstance(value, tuple)


def row_count(matrix):
    return len(matrix)


def column_count(matrix):
    return len(matrix[0])


def is_square(matrix):
    return row_count(matrix) == column_count(matrix)


def make_matrix(rows, columns, entry):
    """The matrix with entry(r, c) in each place, counted from 0."""
    return tuple(
        tuple(Fraction(entry(r, c)) for c in range(columns)) for r in range(rows)
    )


def identity(size):
    return make_matrix(size, size, lambda r, c: r == c)


def zero(rows, columns):
    return make_matrix(rows, columns, lambda r, c: 0)


def transpose(matrix):
    return tuple(zip(*matrix))


def scale(matrix, factor):
    return tuple(tuple(entry * factor for entry in row) for row in matrix)


def add(a, b):
    return tuple(tuple(x + y for x, y in zip(*rows)) for rows in zip(a, b))


def multiply(a, b):
    columns = transpose(b)
    return tuple(
        tuple(sum(x * y for x, y in zip(row, column)) for column in columns)
        for row in a
    )


def beside(a, b):
    return tuple(left + right for left, right in zip(a, b))


def trace(matrix):
    return sum(row[i] for i, row in enumerate(matrix))


@dataclass
class Reduction:
    """The reduced row form of a matrix and the way to it."""

    matrix: tuple
    main_columns: list  # counted from 0
    steps: list  # texts
    determinant: Fraction  # of a square matrix


def reduce_rows(matrix):
    rows = [list(row) for row in matrix]
    main_columns = []
    steps = []
    determinant = Fraction(1)
    for column in range(column_count(matrix)):
        r = len(main_columns)
        found = next((k for k in range(r, len(rows)) if rows[k][column] != 0), None)
        if found is None:
            determinant = Fraction(0)
            continue
        if found != r:
            rows[r], rows[found] = rows[found], rows[r]
            determinant = -determinant
            steps.append(f"swap rows {r + 1} and {found + 1}")
        pivot = rows[r][column]
        determinant *= pivot
        if pivot != 1:
            factor = 1 / pivot
            rows[r] = [entry * factor for entry in rows[r]]
            steps.append(f"row {r + 1} * {factor}")
        for i, row in enumerate(rows):
            factor = row[column]
            if i == r or factor == 0:
                continue
            rows[i] = [x - factor * y for x, y in zip(row, rows[r])]
            sign = "-" if factor > 0 else "+"
            times = "" if abs(factor) == 1 else f"{abs(factor)} * "
            steps.append(f"row {i + 1} {sign} {times}row {r + 1}")
        main_columns.append(column)
        if len(main_columns) == len(rows):
            break
    return Reduction(tuple(map(tuple, rows)), main_columns, steps, determinant)


def rank(matrix):
    return len(reduce_rows(matrix).main_columns)


def determinant_of(matrix):
    return reduce_rows(matrix).determinant


def inverse(matrix):
    """The inverse of a square matrix, or None."""
    size = row_count(matrix)
    reduction = reduce_rows(beside(matrix, identity(size)))
    if reduction.main_columns != list(range(size)):
        return None
    return tuple(row[size:] for row in reduction.matrix)


def over_common_denominator(matrix):
    """A matrix of whole numbers and the number by which to divide it.

    Long calculations are much faster with whole numbers than with fractions.
    """
    denominator = lcm(*(entry.denominator for row in matrix for entry in row))
    whole = tuple(tuple(int(entry * denominator) for entry in row) for row in matrix)
    return whole, denominator


def power(matrix, exponent):
    """A square matrix to a power that is not negative."""
    base, denominator = over_common_denominator(matrix)
    size = row_count(matrix)
    result = tuple(tuple(int(r == c) for c in range(size)) for r in range(size))
    for bit in bin(exponent)[2:]:
        result = multiply(result, result)
        if bit == "1":
            result = multiply(result, base)
    total = denominator**exponent
    return tuple(tuple(Fraction(entry, total) for entry in row) for row in result)


@dataclass
class Solution:
    """All solutions of a system: unknowns in terms of the free ones."""

    constants: dict  # main column -> constant part
    factors: dict  # main column -> list of (free column, factor)


def solve_system(matrix, right_side):
    """Solve matrix * x = right_side (one column); None if impossible."""
    unknowns = column_count(matrix)
    reduction = reduce_rows(beside(matrix, right_side))
    if unknowns in reduction.main_columns:
        return None
    constants = {}
    factors = {}
    for row, main in zip(reduction.matrix, reduction.main_columns):
        constants[main] = row[unknowns]
        factors[main] = [
            (column, -row[column])
            for column in range(unknowns)
            if column not in reduction.main_columns
        ]
    return Solution(constants, factors)


def kernel(matrix):
    """The vectors that span the solutions of matrix * x = 0, not made whole."""
    reduction = reduce_rows(matrix)
    vectors = []
    for free in range(column_count(matrix)):
        if free in reduction.main_columns:
            continue
        vector = [Fraction(0)] * column_count(matrix)
        vector[free] = Fraction(1)
        for row, main in zip(reduction.matrix, reduction.main_columns):
            vector[main] = -row[free]
        vectors.append(vector)
    return vectors


def make_whole(vector):
    """The multiple with whole entries, no common divisor and first sign +."""
    denominator = lcm(*(entry.denominator for entry in vector))
    entries = [int(entry * denominator) for entry in vector]
    divisor = gcd(*entries)
    if next(entry for entry in entries if entry != 0) < 0:
        divisor = -divisor
    return [entry // divisor for entry in entries]


def find_orbit(matrix, vector, most_steps):
    """Multiply the vector by the matrix until it is equal to an earlier one.

    Returns the step, the earlier step and the vector, or None if this does not
    happen in time.
    """
    whole_matrix, matrix_denominator = over_common_denominator(matrix)
    current, denominator = over_common_denominator(vector)
    first_steps = {(current, denominator): 0}
    for step in range(1, most_steps + 1):
        current = multiply(whole_matrix, current)
        denominator *= matrix_denominator
        # In lowest terms, so that equal vectors have equal keys.
        divisor = gcd(denominator, *(entry for (entry,) in current))
        current = tuple((entry // divisor,) for (entry,) in current)
        denominator //= divisor
        key = (current, denominator)
        if key in first_steps:
            entries = [Fraction(entry, denominator) for (entry,) in current]
            return step, first_steps[key], entries
        first_steps[key] = step
    return None


def factor_matrix(matrix):
    """The order of the rows, L and U; None if the matrix has no inverse."""
    size = row_count(matrix)
    upper = [list(row) for row in matrix]
    multiples = [[] for _ in range(size)]
    order = list(range(size))
    for c in range(size):
        found = next((r for r in range(c, size) if upper[r][c] != 0), None)
        if found is None:
            return None
        for rows in (upper, multiples, order):
            rows[c], rows[found] = rows[found], rows[c]
        for r in range(c + 1, size):
            multiple = upper[r][c] / upper[c][c]
            multiples[r].append(multiple)
            upper[r] = [x - multiple * y for x, y in zip(upper[r], upper[c])]
    lower = make_matrix(
        size, size, lambda r, c: multiples[r][c] if c < r else int(r == c)
    )
    return order, lower, tuple(map(tuple, upper))


def characteristic_polynomial(matrix):
    """The factors of det(x * id - matrix), from the highest power down."""
    size = row_count(matrix)
    unit = identity(size)
    factors = [Fraction(1)]
    current = matrix  # method of Faddeev and LeVerrier
    for k in range(1, size + 1):
        factors.append(-trace(current) / k)
        current = multiply(matrix, add(current, scale(unit, factors[-1])))
    return factors


def divide_by_root(polynomial, root):
    """Divide by x - root; return the quotient and the remainder."""
    quotient = []
    value = 0
    for factor in polynomial:
        value = value * root + factor
        quotient.append(value)
    remainder = quotient.pop()
    return quotient, remainder


def whole_roots(polynomial, candidates):
    """The candidates at which the polynomial is 0."""
    (whole,), _ = over_common_denominator((polynomial,))
    return [root for root in candidates if divide_by_root(whole, root)[1] == 0]


def cheapest_products(sizes):
    """Costs and last multiplications for all parts of a chain of matrices.

    Matrix i has sizes[i] rows and sizes[i + 1] columns.  Returns two
    dictionaries with the keys (first, last): the lowest cost, and the last
    matrix of the left factor.
    """
    count = len(sizes) - 1
    costs = {(i, i): 0 for i in range(count)}
    splits = {}
    for length in range(1, count):
        for first in range(count - length):
            last = first + length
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


# ---------------------------------------------------------------------------
# Formatting


def kind_of(value):
    if is_matrix(value):
        return f"{row_count(value)}x{column_count(value)}"
    return "number"


def format_matrix(matrix):
    """The lines of a matrix with aligned columns."""
    texts = [[str(entry) for entry in row] for row in matrix]
    widths = [max(map(len, column)) for column in zip(*texts)]
    return [
        "  ".join(text.rjust(width) for text, width in zip(row, widths))
        for row in texts
    ]


def format_vector(entries):
    return "(" + ", ".join(str(entry) for entry in entries) + ")"


def format_sum(parts):
    """Format parts (factor, word); the word is empty for a constant."""
    text = ""
    for factor, word in parts:
        if factor == 0:
            continue
        if text:
            text += " + " if factor > 0 else " - "
        elif factor < 0:
            text = "-"
        size = abs(factor)
        if not word:
            text += str(size)
        else:
            text += word if size == 1 else f"{size} * {word}"
    return text or "0"


def format_polynomial(factors):
    degree = len(factors) - 1
    words = [f"x^{power}" for power in range(degree, 1, -1)] + ["x", ""]
    return format_sum(zip(factors, words[-len(factors) :]))


# ---------------------------------------------------------------------------
# Functions of expressions


@dataclass(frozen=True)
class Function:
    """A function: what each of its values must be, and how it is calculated.

    A parameter is "matrix", "square", or a function that takes the values and
    returns the largest whole number that is allowed (the smallest is 1).
    """

    parameters: tuple
    calculate: object


def up_to_largest_size(values):
    return LARGEST_SIZE


def up_to_rows(values):
    return row_count(values[0])


def up_to_columns(values):
    return column_count(values[0])


def calculate_inverse(matrix):
    result = inverse(matrix)
    if result is None:
        raise CommandError("matrix has no inverse")
    return result


def calculate_minor(matrix, row, column):
    if row_count(matrix) == 1 or column_count(matrix) == 1:
        raise CommandError(f"minor cannot take {kind_of(matrix)}")
    return tuple(
        tuple(entry for c, entry in enumerate(entries, start=1) if c != column)
        for r, entries in enumerate(matrix, start=1)
        if r != row
    )


def calculate_beside(a, b):
    if row_count(a) != row_count(b):
        raise CommandError(f"beside cannot take {kind_of(a)} and {kind_of(b)}")
    return beside(a, b)


def calculate_below(a, b):
    if column_count(a) != column_count(b):
        raise CommandError(f"below cannot take {kind_of(a)} and {kind_of(b)}")
    return a + b


FUNCTIONS = {
    "det": Function(("square",), determinant_of),
    "trace": Function(("square",), trace),
    "inv": Function(("square",), calculate_inverse),
    "rank": Function(("matrix",), lambda a: Fraction(rank(a))),
    "sum": Function(("matrix",), lambda a: sum(map(sum, a))),
    "id": Function((up_to_largest_size,), identity),
    "zero": Function((up_to_largest_size, up_to_largest_size), zero),
    "row": Function(("matrix", up_to_rows), lambda a, r: (a[r - 1],)),
    "col": Function(
        ("matrix", up_to_columns), lambda a, c: tuple((row[c - 1],) for row in a)
    ),
    "minor": Function(("matrix", up_to_rows, up_to_columns), calculate_minor),
    "beside": Function(("matrix", "matrix"), calculate_beside),
    "below": Function(("matrix", "matrix"), calculate_below),
}


def call_function(name, values):
    """Check the values from left to right and calculate the result."""
    function = FUNCTIONS[name]
    arguments = []
    for parameter, value in zip(function.parameters, values):
        if parameter in ("matrix", "square"):
            fits = is_matrix(value) and (parameter == "matrix" or is_square(value))
            if not fits:
                raise CommandError(f"{name} cannot take {kind_of(value)}")
            arguments.append(value)
        else:
            if is_matrix(value):
                raise CommandError(f"{name} cannot take {kind_of(value)}")
            if value.denominator != 1 or not 1 <= value <= parameter(values):
                raise CommandError(f"{name} cannot take {value}")
            arguments.append(int(value))
    return function.calculate(*arguments)


# ---------------------------------------------------------------------------
# Operators


def check_size(value):
    """Return the result of an operation if it is not too large."""
    rows = value if is_matrix(value) else ((value,),)
    for row in rows:
        for entry in row:
            if abs(entry.numerator) >= NUMBER_LIMIT or entry.denominator >= NUMBER_LIMIT:
                raise CommandError("number too large")
    if len(rows) > LARGEST_SIZE or len(rows[0]) > LARGEST_SIZE:
        raise CommandError("matrix too large")
    return value


def negate(value):
    return scale(value, -1) if is_matrix(value) else -value


def apply_operator(operator, a, b):
    """Calculate a + b, a - b, a * b or a / b."""
    if operator == "/":
        if not is_matrix(b):
            if b == 0:
                raise CommandError("division by zero")
            return scale(a, 1 / b) if is_matrix(a) else a / b
    elif operator == "*":
        if is_matrix(a) and is_matrix(b):
            if column_count(a) == row_count(b):
                return multiply(a, b)
        elif is_matrix(a):
            return scale(a, b)
        elif is_matrix(b):
            return scale(b, a)
        else:
            return a * b
    elif kind_of(a) == kind_of(b):
        if operator == "-":
            b = negate(b)
        return add(a, b) if is_matrix(a) else a + b
    raise CommandError(f"{operator} cannot take {kind_of(a)} and {kind_of(b)}")


def raise_to_power(base, exponent):
    if is_matrix(base) and not is_square(base):
        raise CommandError(f"^ cannot take {kind_of(base)}")
    if abs(exponent) > LARGEST_EXPONENT:
        raise CommandError("exponent too large")
    if not is_matrix(base):
        if base == 0 and exponent < 0:
            raise CommandError("division by zero")
        return base**exponent
    if exponent < 0:
        base = calculate_inverse(base)
    return power(base, abs(exponent))


# ---------------------------------------------------------------------------
# Syntax tree.  evaluate() takes a dictionary with the values of the names.


@dataclass(frozen=True)
class Number:
    value: Fraction

    def evaluate(self, names):
        return self.value


@dataclass(frozen=True)
class Name:
    name: str

    def evaluate(self, names):
        if self.name not in names:
            raise CommandError(f"{self.name} is not known")
        return names[self.name]


@dataclass(frozen=True)
class Call:
    function: str
    arguments: list

    def evaluate(self, names):
        values = [argument.evaluate(names) for argument in self.arguments]
        return check_size(call_function(self.function, values))


@dataclass(frozen=True)
class MatrixLiteral:
    rows: list

    def evaluate(self, names):
        rows = []
        for number, row in enumerate(self.rows, start=1):
            entries = []
            for entry in row:
                value = entry.evaluate(names)
                if is_matrix(value):
                    raise CommandError(f"[] cannot take {kind_of(value)}")
                entries.append(value)
            rows.append(tuple(entries))
            if len(entries) != len(rows[0]):
                raise CommandError(
                    f"row {number} has {len(entries)} entries instead of {len(rows[0])}"
                )
        return check_size(tuple(rows))


@dataclass(frozen=True)
class Transposition:
    operand: object

    def evaluate(self, names):
        value = self.operand.evaluate(names)
        if not is_matrix(value):
            raise CommandError("' cannot take number")
        return transpose(value)


@dataclass(frozen=True)
class Power:
    base: object
    exponent: int

    def evaluate(self, names):
        return check_size(raise_to_power(self.base.evaluate(names), self.exponent))


@dataclass(frozen=True)
class Minus:
    operand: object

    def evaluate(self, names):
        return negate(self.operand.evaluate(names))


@dataclass(frozen=True)
class Operation:
    operator: str
    left: object
    right: object

    def evaluate(self, names):
        left = self.left.evaluate(names)
        right = self.right.evaluate(names)
        return check_size(apply_operator(self.operator, left, right))


# ---------------------------------------------------------------------------
# Tokens and parser

TOKEN_PATTERN = re.compile(r" +|([A-Za-z0-9_]+)|([-+*/^'(),;\[\]])")
NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")


@dataclass(frozen=True)
class Token:
    kind: str  # "number", "name", "function", "end", or the symbol itself
    text: str
    column: int


def classify_word(word, column):
    if re.fullmatch(r"[0-9]+", word):
        if len(word) > MAX_DIGITS:
            raise CommandError(f"column {column}: number too long")
        return "number"
    if word in FUNCTIONS:
        return "function"
    if NAME_PATTERN.fullmatch(word):
        return "name"
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    """Cut line[start:] into tokens; columns count from the start of the line."""
    line = line.rstrip(" ")
    tokens = []
    position = start
    while position < len(line):
        column = position + 1
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise CommandError(
                f"column {column}: unexpected character {line[position]}"
            )
        word, symbol = match.groups()
        if word:
            tokens.append(Token(classify_word(word, column), word, column))
        elif symbol:
            tokens.append(Token(symbol, symbol, column))
        position = match.end()
    tokens.append(Token("end", "end", len(line) + 1))
    return tokens


class Parser:
    """Recursive descent parser that stops at the first impossible token."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.calls = []  # (token of the function, number of values)

    def parse(self):
        expression = self.sum()
        self.expect("end")
        for token, count in sorted(self.calls, key=lambda call: call[0].column):
            wanted = len(FUNCTIONS[token.text].parameters)
            if count != wanted:
                raise CommandError(
                    f"column {token.column}: {token.text} takes {wanted} values"
                )
        return expression

    @property
    def kind(self):
        return self.tokens[self.position].kind

    def expect(self, kind):
        token = self.tokens[self.position]
        if token.kind != kind:
            raise CommandError(f"column {token.column}: unexpected {token.text}")
        self.position += 1
        return token

    def accept(self, kind):
        if self.kind != kind:
            return False
        self.position += 1
        return True

    def sum(self):
        return self.operations(("+", "-"), self.product)

    def product(self):
        return self.operations(("*", "/"), self.signed)

    def operations(self, operators, parse_operand):
        """Operations of the same rank from left to right."""
        left = parse_operand()
        while self.kind in operators:
            operator = self.expect(self.kind).text
            left = Operation(operator, left, parse_operand())
        return left

    def signed(self):
        if self.accept("-"):
            return Minus(self.signed())
        return self.power()

    def power(self):
        base = self.primary()
        while self.accept("'"):
            base = Transposition(base)
        if not self.accept("^"):
            return base
        sign = -1 if self.accept("-") else 1
        return Power(base, sign * int(self.expect("number").text))

    def primary(self):
        if self.kind == "name":
            return Name(self.expect("name").text)
        if self.kind == "function":
            token = self.expect("function")
            self.expect("(")
            arguments = self.expressions()
            self.expect(")")
            self.calls.append((token, len(arguments)))
            return Call(token.text, arguments)
        if self.accept("("):
            inner = self.sum()
            self.expect(")")
            return inner
        if self.accept("["):
            rows = [self.expressions()]
            while self.accept(";"):
                rows.append(self.expressions())
            self.expect("]")
            return MatrixLiteral(rows)
        return Number(Fraction(int(self.expect("number").text)))

    def expressions(self):
        """One or more expressions with commas between them."""
        found = [self.sum()]
        while self.accept(","):
            found.append(self.sum())
        return found


# ---------------------------------------------------------------------------
# Commands


class LineReader:
    """The lines of the input that count, each with its number."""

    def __init__(self, text):
        self.lines = [
            (number, line)
            for number, line in enumerate(text.split("\n"), start=1)
            if line.strip() and not line.strip().startswith("#")
        ]
        self.position = 0

    def __iter__(self):
        while self.position < len(self.lines):
            self.position += 1
            yield self.lines[self.position - 1]

    def take_block(self):
        """Take all lines up to the next end; None if there is no end."""
        block = []
        for number, line in self:
            if line.strip() == "end":
                return block
            block.append((number, line))
        return None


ENTRY_PATTERN = re.compile(r"(-?[0-9]{1,12})(?:/([0-9]{1,12}))?")


def parse_entry(text):
    match = ENTRY_PATTERN.fullmatch(text)
    if not match or (match[2] and int(match[2]) == 0):
        raise CommandError(f"bad entry {text}")
    return Fraction(int(match[1]), int(match[2] or 1))


def parse_matrix_rows(block):
    rows = []
    for number, line in block:
        try:
            row = tuple(parse_entry(text) for text in line.split())
            if len(row) > LARGEST_SIZE:
                raise CommandError(f"more than {LARGEST_SIZE} entries")
            if rows and len(row) != len(rows[0]):
                raise CommandError(f"{len(row)} entries instead of {len(rows[0])}")
            if len(rows) == LARGEST_SIZE:
                raise CommandError(f"more than {LARGEST_SIZE} rows")
        except CommandError as error:
            raise CommandError(str(error), number) from None
        rows.append(row)
    if not rows:
        raise CommandError("no rows")
    return tuple(rows)


def check_name(field):
    if not NAME_PATTERN.fullmatch(field) or field in FUNCTIONS:
        raise CommandError(f"bad field {field}")


class Calculator:
    """The state of the program; every cmd_ method carries out one command."""

    def __init__(self, reader, output):
        self.reader = reader
        self.output = output
        self.values = {}
        # Commands whose fields are only NAMEs: handler, fewest, most fields
        self.name_commands = {
            "drop": (self.cmd_drop, 1, 1),
            "list": (self.cmd_list, 0, 0),
            "reduce": (self.cmd_reduce, 1, 1),
            "solve": (self.cmd_solve, 2, 2),
            "kernel": (self.cmd_kernel, 1, 1),
            "factor": (self.cmd_factor, 1, 1),
            "eigen": (self.cmd_eigen, 1, 1),
            "express": (self.cmd_express, 2, 13),
            "orbit": (self.cmd_orbit, 2, 2),
            "traits": (self.cmd_traits, 1, 1),
            "chain": (self.cmd_chain, 2, 20),
        }

    def execute(self, line):
        word, *fields = line.split()
        if word == "matrix":
            self.cmd_matrix(fields)
        elif word == "let":
            self.cmd_let(line, fields)
        elif word == "print":
            self.cmd_print(line, fields)
        elif word in self.name_commands:
            handler, fewest, most = self.name_commands[word]
            if not fewest <= len(fields) <= most:
                raise CommandError("wrong number of fields")
            for field in fields:
                check_name(field)
            handler(*fields)
        else:
            raise CommandError(f"unknown command {word}")

    # Helpers

    def evaluate(self, line, start):
        """The value of the expression that begins at line[start]."""
        return Parser(tokenize(line, start)).parse().evaluate(self.values)

    def matrices(self, *names):
        """The matrices with these names."""
        for name in names:
            if name not in self.values:
                raise CommandError(f"{name} is not known")
            if not is_matrix(self.values[name]):
                raise CommandError(f"{name} is a number")
        return [self.values[name] for name in names]

    def square_matrix(self, name):
        (matrix,) = self.matrices(name)
        self.require_square(name, matrix)
        return matrix

    @staticmethod
    def require_square(name, matrix):
        if not is_square(matrix):
            raise CommandError(f"{name} is {kind_of(matrix)}, not square")

    @staticmethod
    def require_column(name, matrix, rows):
        if (row_count(matrix), column_count(matrix)) != (rows, 1):
            raise CommandError(f"{name} is {kind_of(matrix)}, not {rows}x1")

    def print_matrix(self, matrix):
        self.output.extend(format_matrix(matrix))

    # Values

    def cmd_matrix(self, fields):
        block = self.reader.take_block()
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        check_name(fields[0])
        if block is None:
            raise CommandError("matrix without end")
        self.values[fields[0]] = parse_matrix_rows(block)

    def cmd_let(self, line, fields):
        if len(fields) < 3:
            raise CommandError("wrong number of fields")
        check_name(fields[0])
        if fields[1] != "=":
            raise CommandError(f"bad field {fields[1]}")
        # The fields before contain no other =, so this is the right one.
        self.values[fields[0]] = self.evaluate(line, line.index("=") + 1)

    def cmd_print(self, line, fields):
        if not fields:
            raise CommandError("wrong number of fields")
        value = self.evaluate(line, line.index("print") + len("print"))
        if is_matrix(value):
            self.print_matrix(value)
        else:
            self.output.append(str(value))

    def cmd_drop(self, name):
        if name not in self.values:
            raise CommandError(f"{name} is not known")
        del self.values[name]

    def cmd_list(self):
        for name, value in sorted(self.values.items()):
            text = kind_of(value) if is_matrix(value) else str(value)
            self.output.append(f"{name}: {text}")
        if not self.values:
            self.output.append("nothing known")

    # Linear algebra

    def cmd_reduce(self, name):
        (matrix,) = self.matrices(name)
        reduction = reduce_rows(matrix)
        self.output.extend(reduction.steps)
        self.output.append(f"{len(reduction.steps)} steps")
        self.print_matrix(reduction.matrix)

    def cmd_solve(self, name, right_name):
        matrix, right_side = self.matrices(name, right_name)
        self.require_column(right_name, right_side, row_count(matrix))
        solution = solve_system(matrix, right_side)
        if solution is None:
            self.output.append("no solution")
            return
        for column in range(column_count(matrix)):
            unknown = f"x{column + 1}"
            if column not in solution.constants:
                self.output.append(f"{unknown} is free")
                continue
            parts = [(solution.constants[column], "")]
            parts += [(f, f"x{free + 1}") for free, f in solution.factors[column]]
            self.output.append(f"{unknown} = {format_sum(parts)}")

    def cmd_kernel(self, name):
        (matrix,) = self.matrices(name)
        vectors = kernel(matrix)
        self.output.append(f"dimension {len(vectors)}")
        self.output.extend(format_vector(make_whole(vector)) for vector in vectors)

    def cmd_factor(self, name):
        factors = factor_matrix(self.square_matrix(name))
        if factors is None:
            raise CommandError(f"{name} has no inverse")
        order, lower, upper = factors
        self.output.append("rows " + " ".join(str(row + 1) for row in order))
        self.output.append("lower")
        self.print_matrix(lower)
        self.output.append("upper")
        self.print_matrix(upper)

    def cmd_eigen(self, name):
        matrix = self.square_matrix(name)
        rest = characteristic_polynomial(matrix)
        self.output.append(f"polynomial {format_polynomial(rest)}")
        for value in whole_roots(rest, EIGENVALUE_RANGE):
            times = 0
            quotient, remainder = divide_by_root(rest, value)
            while remainder == 0:
                rest = quotient
                times += 1
                quotient, remainder = divide_by_root(rest, value)
            shifted = add(matrix, scale(identity(row_count(matrix)), -value))
            vectors = " ".join(
                format_vector(make_whole(vector)) for vector in kernel(shifted)
            )
            self.output.append(f"value {value}, {times} times: {vectors}")
        if len(rest) > 1:
            self.output.append(f"rest {format_polynomial(rest)}")

    def cmd_express(self, name, *other_names):
        target, *others = self.matrices(name, *other_names)
        for other_name, other in zip(other_names, others):
            if kind_of(other) != kind_of(target):
                raise CommandError(
                    f"{other_name} is {kind_of(other)}, not {kind_of(target)}"
                )
        # Every matrix becomes one column of a system of equations.
        columns = [sum(other, ()) for other in others]
        solution = solve_system(transpose(columns), transpose([sum(target, ())]))
        if solution is None:
            self.output.append("not possible")
            return
        parts = [
            (solution.constants.get(i, 0), other_name)
            for i, other_name in enumerate(other_names)
        ]
        self.output.append(f"{name} = {format_sum(parts)}")

    def cmd_orbit(self, name, vector_name):
        matrix, vector = self.matrices(name, vector_name)
        self.require_square(name, matrix)
        self.require_column(vector_name, vector, row_count(matrix))
        found = find_orbit(matrix, vector, ORBIT_STEPS)
        if found is None:
            self.output.append(f"never back in {ORBIT_STEPS} steps")
            return
        step, earlier_step, entries = found
        self.output.append(
            f"back after {step} steps to step {earlier_step}: {format_vector(entries)}"
        )

    def cmd_traits(self, name):
        (matrix,) = self.matrices(name)
        parts = [f"{name}: {kind_of(matrix)}", f"rank {rank(matrix)}"]
        self.output.append(", ".join(parts + traits(matrix)))

    def cmd_chain(self, *names):
        matrices = self.matrices(*names)
        for i in range(len(names) - 1):
            left, right = matrices[i : i + 2]
            if column_count(left) != row_count(right):
                raise CommandError(
                    f"{names[i]} is {kind_of(left)} and "
                    f"{names[i + 1]} is {kind_of(right)}"
                )
        sizes = [row_count(matrices[0])] + [column_count(m) for m in matrices]
        costs, splits = cheapest_products(sizes)
        last = len(names) - 1

        def format_product(first, last):
            if first == last:
                return names[first]
            split = splits[first, last]
            parts = [(first, split), (split + 1, last)]
            return " * ".join(
                f"({format_product(*part)})" if part[0] < part[1] else names[part[0]]
                for part in parts
            )

        from_left = sum(sizes[0] * sizes[i] * sizes[i + 1] for i in range(1, last + 1))
        self.output.append(format_product(0, last))
        self.output.append(
            f"{costs[0, last]} multiplications instead of {from_left}"
        )


def traits(matrix):
    """The words that describe a matrix."""
    entries = [(r, c, x) for r, row in enumerate(matrix) for c, x in enumerate(row)]
    is_stochastic = all(x >= 0 for _, _, x in entries) and all(
        sum(row) == 1 for row in matrix
    )
    words = []
    if is_square(matrix):
        size = row_count(matrix)
        flipped = transpose(matrix)
        checks = [
            ("square", True),
            ("symmetric", flipped == matrix),
            ("skew", flipped == negate(matrix)),
            ("diagonal", all(x == 0 for r, c, x in entries if r != c)),
            ("upper", all(x == 0 for r, c, x in entries if r > c)),
            ("lower", all(x == 0 for r, c, x in entries if r < c)),
            ("invertible", rank(matrix) == size),
            ("orthogonal", multiply(matrix, flipped) == identity(size)),
            ("idempotent", multiply(matrix, matrix) == matrix),
            ("nilpotent", power(matrix, size) == zero(size, size)),
        ]
        words = [word for word, is_right in checks if is_right]
    return words + ["stochastic"] if is_stochastic else words


def run(text):
    """Carry out all commands of the input and return the lines of the output."""
    output = []
    reader = LineReader(text)
    calculator = Calculator(reader, output)
    for number, line in reader:
        try:
            calculator.execute(line)
        except CommandError as error:
            output.append(f"line {error.line or number}: {error}")
    return output


def main():
    sys.setrecursionlimit(20000)  # expressions can be nested deeply
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # exact results can be very long
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
