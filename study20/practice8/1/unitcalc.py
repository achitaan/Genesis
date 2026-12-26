"""A calculator that keeps track of physical units.

Each input line is either blank, a comment starting with '#', an assignment
such as ``speed = 90 km / 1 h``, or an expression, optionally followed by
``to UNIT`` to choose the unit of the printed result.
"""

import math
import re
import sys
from typing import NamedTuple

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
OPERATOR_RE = re.compile(r"\*\*|[-+*/^()=,]")
SPACE_RE = re.compile(r"[ \t]+")
COMMENT_RE = re.compile(r"#.*")

TOKEN_PATTERNS = (
    ("number", NUMBER_RE),
    ("name", NAME_RE),
    ("op", OPERATOR_RE),
    ("space", SPACE_RE),
    ("comment", COMMENT_RE),
)
IGNORED_KINDS = {"space", "comment"}

# Dimensions are exponents of (length, mass, time).
BASE_SYMBOLS = ("m", "kg", "s")
SCALAR = (0, 0, 0)
LENGTH = (1, 0, 0)
MASS = (0, 1, 0)
TIME = (0, 0, 1)

UNITS = {
    "mm": (0.001, LENGTH),
    "cm": (0.01, LENGTH),
    "m": (1.0, LENGTH),
    "km": (1000.0, LENGTH),
    "mi": (1609.344, LENGTH),
    "g": (0.001, MASS),
    "kg": (1.0, MASS),
    "t": (1000.0, MASS),
    "s": (1.0, TIME),
    "min": (60.0, TIME),
    "h": (3600.0, TIME),
    "N": (1.0, (1, 1, -2)),
    "J": (1.0, (2, 1, -2)),
    "W": (1.0, (2, 1, -3)),
}

MAX_EXPONENT = 12


class CalcError(Exception):
    """A problem with the user's input; column is None when unknown."""

    def __init__(self, message, column=None):
        super().__init__(message)
        self.column = column

    def __str__(self):
        message = super().__str__()
        if self.column is None:
            return message
        return f"{message} (column {self.column + 1})"


class Token(NamedTuple):
    kind: str
    text: str
    column: int


class Quantity(NamedTuple):
    """A value in SI base units together with its dimension."""

    value: float
    dim: tuple

    def describe(self):
        unit = format_dimension(self.dim)
        number = format_number(self.value)
        return f"{number} {unit}" if unit else number


def format_number(value):
    return f"{value:.6g}"


def format_dimension(dim):
    parts = []
    for symbol, power in zip(BASE_SYMBOLS, dim):
        if power == 1:
            parts.append(symbol)
        elif power:
            parts.append(f"{symbol}^{power}")
    return " ".join(parts)


def tokenize(line):
    tokens = []
    position = 0
    while position < len(line):
        for kind, pattern in TOKEN_PATTERNS:
            match = pattern.match(line, position)
            if match:
                break
        else:
            raise CalcError(f"unexpected character {line[position]!r}", position)
        if kind not in IGNORED_KINDS:
            tokens.append(Token(kind, match.group(), position))
        position = match.end()
    tokens.append(Token("end", "", len(line)))
    return tokens


def require_scalar(quantity, what):
    if quantity.dim != SCALAR:
        raise CalcError(f"{what} must be a plain number, not {quantity.describe()}")
    return quantity.value


def add(left, right, sign=1):
    if left.dim != right.dim:
        raise CalcError(
            f"cannot combine {left.describe()} with {right.describe()}"
        )
    return Quantity(left.value + sign * right.value, left.dim)


def multiply(left, right):
    dim = tuple(a + b for a, b in zip(left.dim, right.dim))
    return Quantity(left.value * right.value, dim)


def divide(left, right):
    if right.value == 0:
        raise CalcError("division by zero")
    dim = tuple(a - b for a, b in zip(left.dim, right.dim))
    return Quantity(left.value / right.value, dim)


def power(base, exponent):
    number = require_scalar(exponent, "exponent")
    if number != int(number) or abs(number) > MAX_EXPONENT:
        raise CalcError(f"exponent must be a whole number up to {MAX_EXPONENT}")
    number = int(number)
    if base.value == 0 and number < 0:
        raise CalcError("division by zero")
    return Quantity(base.value ** number, tuple(d * number for d in base.dim))


def square_root(quantity):
    if quantity.value < 0:
        raise CalcError("square root of a negative quantity")
    if any(d % 2 for d in quantity.dim):
        raise CalcError(f"no square root of unit {format_dimension(quantity.dim)}")
    return Quantity(math.sqrt(quantity.value), tuple(d // 2 for d in quantity.dim))


def largest(*quantities):
    first = quantities[0]
    for other in quantities[1:]:
        add(first, other)  # Checks that the units agree.
    return max(quantities, key=lambda q: q.value)


# Function name -> (implementation, minimum arguments, maximum arguments).
FUNCTIONS = {
    "sqrt": (square_root, 1, 1),
    "abs": (lambda q: Quantity(abs(q.value), q.dim), 1, 1),
    "max": (largest, 1, None),
}


class Parser:
    """Recursive descent parser that evaluates while it parses.

    statement := [NAME '='] sum ['to' NAME]
    sum       := product (('+' | '-') product)*
    product   := unary (('*' | '/') unary)*
    unary     := '-' unary | power
    power     := atom [('^' | '**') unary]
    atom      := NUMBER [UNIT] | NAME | NAME '(' args ')' | '(' sum ')'
    """

    def __init__(self, tokens, variables):
        self.tokens = tokens
        self.variables = variables
        self.index = 0

    @property
    def current(self):
        return self.tokens[self.index]

    def advance(self):
        token = self.current
        self.index += 1
        return token

    def accept(self, *texts):
        if self.current.kind != "end" and self.current.text in texts:
            return self.advance()
        return None

    def expect(self, text):
        if not self.accept(text):
            raise self.unexpected(f"expected {text!r}")

    def unexpected(self, message):
        found = self.current.text or "end of line"
        return CalcError(f"{message}, found {found}", self.current.column)

    def statement(self):
        """Return the text to print for this line."""
        target = None
        if self.current.kind == "name" and self.tokens[self.index + 1].text == "=":
            target = self.advance()
            self.advance()
            if target.text in UNITS or target.text in FUNCTIONS or target.text == "to":
                raise CalcError(f"{target.text!r} is reserved", target.column)
        result = self.sum()
        text = result.describe()
        if self.accept("to"):
            text = self.converted(result)
        if self.current.kind != "end":
            raise self.unexpected("expected an operator")
        if target is None:
            return text
        self.variables[target.text] = result
        return f"{target.text} = {text}"

    def converted(self, quantity):
        token = self.advance()
        if token.text not in UNITS:
            raise CalcError(f"unknown unit {token.text!r}", token.column)
        factor, dim = UNITS[token.text]
        if dim != quantity.dim:
            raise CalcError(f"cannot express {quantity.describe()} in {token.text}")
        return f"{format_number(quantity.value / factor)} {token.text}"

    def sum(self):
        left = self.product()
        while operator := self.accept("+", "-"):
            sign = 1 if operator.text == "+" else -1
            left = add(left, self.product(), sign)
        return left

    def product(self):
        left = self.unary()
        while operator := self.accept("*", "/"):
            combine = multiply if operator.text == "*" else divide
            left = combine(left, self.unary())
        return left

    def unary(self):
        if self.accept("-"):
            operand = self.unary()
            return Quantity(-operand.value, operand.dim)
        return self.power()

    def power(self):
        base = self.atom()
        if self.accept("^", "**"):
            return power(base, self.unary())
        return base

    def atom(self):
        if self.accept("("):
            inner = self.sum()
            self.expect(")")
            return inner
        if self.current.kind == "number":
            return self.literal()
        if self.current.kind == "name":
            token = self.advance()
            if self.accept("("):
                return self.call(token)
            return self.lookup(token)
        raise self.unexpected("expected a value")

    def literal(self):
        value = float(self.advance().text)
        if self.current.kind == "name" and self.current.text in UNITS:
            factor, dim = UNITS[self.advance().text]
            return Quantity(value * factor, dim)
        return Quantity(value, SCALAR)

    def lookup(self, token):
        if token.text in self.variables:
            return self.variables[token.text]
        if token.text in UNITS:
            return Quantity(*UNITS[token.text])
        raise CalcError(f"unknown name {token.text!r}", token.column)

    def call(self, token):
        if token.text not in FUNCTIONS:
            raise CalcError(f"unknown function {token.text!r}", token.column)
        function, minimum, maximum = FUNCTIONS[token.text]
        arguments = []
        if not self.accept(")"):
            arguments.append(self.sum())
            while self.accept(","):
                arguments.append(self.sum())
            self.expect(")")
        too_many = maximum is not None and len(arguments) > maximum
        if len(arguments) < minimum or too_many:
            raise CalcError(
                f"wrong number of arguments for {token.text}: {len(arguments)}",
                token.column,
            )
        return function(*arguments)


def main():
    variables = {}
    failures = 0
    for number, line in enumerate(sys.stdin.read().splitlines(), start=1):
        try:
            tokens = tokenize(line)
            if tokens[0].kind == "end":
                continue
            print(f"{number}: {Parser(tokens, variables).statement()}")
        except CalcError as error:
            failures += 1
            print(f"{number}: error: {error}")
        except OverflowError:
            failures += 1
            print(f"{number}: error: result is too large")
    print(f"{len(variables)} variables, {failures} errors")
    for name in sorted(variables):
        print(f"  {name:<10} {variables[name].describe()}")


if __name__ == "__main__":
    main()
