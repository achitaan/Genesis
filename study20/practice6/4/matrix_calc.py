"""Exact matrix calculator.

Input is a sequence of matrix definitions and commands:

    matrix A
    1 2
    3 4/5
    end
    let B = A * A^T - 2 * A
    det A
    solve A 5 6

Every number is a rational, so no result is ever rounded.
"""
from __future__ import annotations

import re
import sys
from fractions import Fraction
from typing import Callable, Iterable, Iterator, Sequence, Union


class MatrixError(Exception):
    """Raised for anything the user can get wrong."""


class Matrix:
    __slots__ = ("rows", "height", "width")

    def __init__(self, rows: Iterable[Iterable[Fraction | int]]) -> None:
        self.rows = tuple(tuple(Fraction(x) for x in row) for row in rows)
        self.height = len(self.rows)
        self.width = len(self.rows[0]) if self.rows else 0
        if self.width == 0:
            raise MatrixError("a matrix needs at least one entry")
        if any(len(row) != self.width for row in self.rows):
            raise MatrixError("rows have different lengths")

    @classmethod
    def identity(cls, n: int) -> Matrix:
        return cls([[int(i == j) for j in range(n)] for i in range(n)])

    @property
    def shape(self) -> str:
        return f"{self.height}x{self.width}"

    @property
    def is_square(self) -> bool:
        return self.height == self.width

    def __getitem__(self, where: tuple[int, int]) -> Fraction:
        i, j = where
        return self.rows[i][j]

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Matrix) and self.rows == other.rows

    def __hash__(self) -> int:
        return hash(self.rows)

    def _entrywise(self, other: Matrix, op: Callable, name: str) -> Matrix:
        if self.shape != other.shape:
            raise MatrixError(f"cannot {name} {self.shape} and {other.shape}")
        return Matrix(map(op, a, b) for a, b in zip(self.rows, other.rows))

    def __add__(self, other: Matrix) -> Matrix:
        return self._entrywise(other, Fraction.__add__, "add")

    def __sub__(self, other: Matrix) -> Matrix:
        return self._entrywise(other, Fraction.__sub__, "subtract")

    def __neg__(self) -> Matrix:
        return self.scale(Fraction(-1))

    def __matmul__(self, other: Matrix) -> Matrix:
        if self.width != other.height:
            raise MatrixError(f"cannot multiply {self.shape} by {other.shape}")
        columns = list(zip(*other.rows))
        return Matrix(
            [sum(a * b for a, b in zip(row, column)) for column in columns]
            for row in self.rows
        )

    def __pow__(self, exponent: int) -> Matrix:
        self.require_square("a power")
        base = self if exponent >= 0 else self.inverse()
        exponent = abs(exponent)
        result = Matrix.identity(self.height)
        while exponent:
            if exponent & 1:
                result = result @ base
            base = base @ base
            exponent >>= 1
        return result

    def scale(self, factor: Fraction) -> Matrix:
        return Matrix([factor * x for x in row] for row in self.rows)

    def transpose(self) -> Matrix:
        return Matrix(zip(*self.rows))

    def require_square(self, what: str) -> None:
        if not self.is_square:
            raise MatrixError(f"{what} needs a square matrix, not {self.shape}")

    def reduced(self) -> tuple[Matrix, list[int], Fraction]:
        """Return the reduced row echelon form, the pivot columns, and the
        product of pivots with the sign of the row swaps."""
        rows = [list(row) for row in self.rows]
        pivots: list[int] = []
        factor = Fraction(1)
        for col in range(self.width):
            top = len(pivots)
            if top == self.height:
                break
            found = next((r for r in range(top, self.height) if rows[r][col]), None)
            if found is None:
                continue
            if found != top:
                rows[top], rows[found] = rows[found], rows[top]
                factor = -factor
            pivot = rows[top][col]
            factor *= pivot
            rows[top] = [x / pivot for x in rows[top]]
            for r, row in enumerate(rows):
                if r != top and row[col]:
                    times = row[col]
                    rows[r] = [x - times * y for x, y in zip(row, rows[top])]
            pivots.append(col)
        return Matrix(rows), pivots, factor

    def determinant(self) -> Fraction:
        self.require_square("a determinant")
        _, pivots, factor = self.reduced()
        return factor if len(pivots) == self.height else Fraction(0)

    def beside(self, other: Matrix) -> Matrix:
        return Matrix(a + b for a, b in zip(self.rows, other.rows, strict=True))

    def inverse(self) -> Matrix:
        self.require_square("an inverse")
        n = self.height
        reduced, pivots, _ = self.beside(Matrix.identity(n)).reduced()
        if pivots != list(range(n)):
            raise MatrixError("matrix is singular")
        return Matrix(row[n:] for row in reduced.rows)

    def null_space(self) -> list[tuple[Fraction, ...]]:
        reduced, pivots, _ = self.reduced()
        basis = []
        for free in (c for c in range(self.width) if c not in pivots):
            vector = [Fraction(0)] * self.width
            vector[free] = Fraction(1)
            for r, col in enumerate(pivots):
                vector[col] = -reduced[r, free]
            basis.append(tuple(vector))
        return basis

    def characteristic(self) -> list[Fraction]:
        """Coefficients of det(xI - A), highest power first (Faddeev-LeVerrier)."""
        self.require_square("a characteristic polynomial")
        coefficients = [Fraction(1)]
        partial = Matrix.identity(self.height)
        for k in range(1, self.height + 1):
            product = self @ partial
            c = -sum(product[i, i] for i in range(self.height)) / k
            coefficients.append(c)
            partial = product + Matrix.identity(self.height).scale(c)
        return coefficients

    def __str__(self) -> str:
        cells = [[str(x) for x in row] for row in self.rows]
        widths = [max(map(len, column)) for column in zip(*cells)]
        return "\n".join(
            "  [ " + "  ".join(c.rjust(w) for c, w in zip(row, widths)) + " ]"
            for row in cells
        )


Value = Union[Matrix, Fraction]

TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z]\w*)|([-+*/^()]))")


class Evaluator:
    """Recursive descent over + - * / ^ with ^T for transpose."""

    def __init__(self, text: str, names: dict[str, Matrix]) -> None:
        self.names = names
        self.tokens = list(self._scan(text))
        self.at = 0

    @staticmethod
    def _scan(text: str) -> Iterator[str]:
        text = text.rstrip()
        position = 0
        while position < len(text):
            found = TOKEN.match(text, position)
            if not found:
                raise MatrixError(f"unexpected character {text[position:].strip()[0]!r}")
            yield found[found.lastindex or 0]
            position = found.end()

    def peek(self) -> str:
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def take(self) -> str:
        token = self.peek()
        if not token:
            raise MatrixError("expression ends too early")
        self.at += 1
        return token

    def evaluate(self) -> Value:
        value = self.sum()
        if self.peek():
            raise MatrixError(f"unexpected {self.peek()!r}")
        return value

    def sum(self) -> Value:
        value = self.product()
        while self.peek() in ("+", "-"):
            operator = self.take()
            right = self.product()
            if isinstance(value, Matrix) != isinstance(right, Matrix):
                raise MatrixError("cannot add a number and a matrix")
            value = value + right if operator == "+" else value - right  # type: ignore
        return value

    def product(self) -> Value:
        value = self.unary()
        while self.peek() in ("*", "/"):
            if self.take() == "*":
                value = multiply(value, self.unary())
                continue
            divisor = self.unary()
            if isinstance(divisor, Matrix):
                raise MatrixError("cannot divide by a matrix; use ^-1")
            if divisor == 0:
                raise MatrixError("division by zero")
            value = multiply(value, 1 / divisor)
        return value

    def unary(self) -> Value:
        if self.peek() == "-":
            self.take()
            return -self.unary()
        return self.power()

    def power(self) -> Value:
        value = self.atom()
        while self.peek() == "^":
            self.take()
            token = self.take()
            if token == "T":
                if not isinstance(value, Matrix):
                    raise MatrixError("only a matrix can be transposed")
                value = value.transpose()
                continue
            sign = 1
            if token == "-":
                sign, token = -1, self.take()
            if not token.isdigit() or int(token) > 200:
                raise MatrixError(f"bad exponent {token!r}")
            if value == 0 and sign < 0:
                raise MatrixError("division by zero")
            value = value ** (sign * int(token))
        return value

    def atom(self) -> Value:
        token = self.take()
        if token == "(":
            value = self.sum()
            if self.take() != ")":
                raise MatrixError("missing )")
            return value
        if token[0].isdigit():
            return Fraction(token)
        if token in self.names:
            return self.names[token]
        if re.fullmatch(r"I\d", token) and token != "I0":
            return Matrix.identity(int(token[1:]))
        raise MatrixError(f"unknown name {token!r}" if token[0].isalpha()
                          else f"unexpected {token!r}")


def multiply(left: Value, right: Value) -> Value:
    if isinstance(left, Matrix):
        return left @ right if isinstance(right, Matrix) else left.scale(right)
    return right.scale(left) if isinstance(right, Matrix) else left * right


def parse_numbers(words: Sequence[str]) -> list[Fraction]:
    try:
        return [Fraction(word) for word in words]
    except (ValueError, ZeroDivisionError):
        raise MatrixError(f"bad number in {' '.join(words)!r}") from None


def format_vector(vector: Iterable[Fraction]) -> str:
    return "(" + ", ".join(map(str, vector)) + ")"


def format_polynomial(coefficients: Sequence[Fraction]) -> str:
    pieces: list[str] = []
    for power, c in zip(range(len(coefficients) - 1, -1, -1), coefficients):
        if c == 0:
            continue
        variable = {0: "", 1: "x"}.get(power, f"x^{power}")
        size = "" if abs(c) == 1 and variable else str(abs(c))
        sign = ("-" if c < 0 else "") if not pieces else (" - " if c < 0 else " + ")
        pieces.append(f"{sign}{size}{variable}")
    return "".join(pieces)


class Session:
    def __init__(self, lines: Iterable[str]) -> None:
        self.lines = iter(lines)
        self.names: dict[str, Matrix] = {}

    def run(self) -> None:
        for raw in self.lines:
            line = raw.partition("#")[0].strip()
            if not line:
                continue
            print(f"> {line}")
            command, _, rest = line.partition(" ")
            handler = getattr(self, f"do_{command}", None)
            try:
                if handler is None:
                    raise MatrixError(f"unknown command {command!r}")
                handler(rest.strip())
            except MatrixError as problem:
                print(f"  error: {problem}")

    def matrix_of(self, text: str) -> Matrix:
        value = Evaluator(text, self.names).evaluate()
        if not isinstance(value, Matrix):
            raise MatrixError("expected a matrix, got a number")
        return value

    def do_matrix(self, name: str) -> None:
        body = []
        for raw in self.lines:
            row = raw.partition("#")[0].split()
            if row == ["end"]:
                break
            if row:
                body.append(row)
        else:
            raise MatrixError("matrix is missing its 'end'")
        self.store(name, Matrix([parse_numbers(row) for row in body]))
        print(f"  {name} is {self.names[name].shape}")

    def store(self, name: str, value: Matrix) -> None:
        if not re.fullmatch(r"[A-Za-z]\w*", name) or re.fullmatch(r"T|I\d", name):
            raise MatrixError(f"{name!r} cannot be used as a name")
        self.names[name] = value

    def do_let(self, text: str) -> None:
        name, equals, expression = text.partition("=")
        if not equals:
            raise MatrixError("use: let NAME = EXPRESSION")
        self.store(name.strip(), self.matrix_of(expression))
        print(self.names[name.strip()])

    def do_show(self, text: str) -> None:
        value = Evaluator(text, self.names).evaluate()
        print(value if isinstance(value, Matrix) else f"  {value}")

    def do_det(self, text: str) -> None:
        print(f"  {self.matrix_of(text).determinant()}")

    def do_rref(self, text: str) -> None:
        reduced, pivots, _ = self.matrix_of(text).reduced()
        print(reduced)
        print(f"  rank {len(pivots)}")

    def do_kernel(self, text: str) -> None:
        basis = self.matrix_of(text).null_space()
        print("  " + (" ".join(map(format_vector, basis)) or "only the zero vector"))

    def do_charpoly(self, text: str) -> None:
        print("  " + format_polynomial(self.matrix_of(text).characteristic()))

    def do_solve(self, text: str) -> None:
        name, *words = text.split() or [""]
        matrix = self.matrix_of(name)
        target = parse_numbers(words)
        if len(target) != matrix.height:
            raise MatrixError(f"need {matrix.height} right-hand values, got {len(target)}")
        reduced, pivots, _ = matrix.beside(Matrix([x] for x in target)).reduced()
        if matrix.width in pivots:
            print("  no solution")
            return
        point = [Fraction(0)] * matrix.width
        for r, col in enumerate(pivots):
            point[col] = reduced[r, matrix.width]
        print(f"  x = {format_vector(point)}")
        for i, vector in enumerate(matrix.null_space(), 1):
            print(f"      + t{i} * {format_vector(vector)}")


if __name__ == "__main__":
    Session(sys.stdin).run()
