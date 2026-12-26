"""Exact matrix calculator and linear system solver.

Input statements, one per line:
    A = [1 2; 3 4]          define a matrix (entries may be fractions)
    B = A * A' + 2 * I(2)   evaluate an expression and store it
    det(B)                  print the value of an expression
    solve 2x + 3y = 5; x - y = 1
Functions: det, rank, inv, tr, rref, I, null
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from functools import reduce
from operator import mul

MAX_SIZE = 12


class CalcError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Matrix:
    rows: tuple[tuple[Fraction, ...], ...]

    @classmethod
    def of(cls, rows) -> Matrix:
        data = tuple(tuple(Fraction(x) for x in row) for row in rows)
        if not data or not data[0]:
            raise CalcError("empty matrix")
        if len({len(row) for row in data}) != 1:
            raise CalcError("ragged rows")
        if len(data) > MAX_SIZE or len(data[0]) > MAX_SIZE:
            raise CalcError("matrix too large")
        return cls(data)

    @classmethod
    def identity(cls, n: int) -> Matrix:
        return cls.of([[int(i == j) for j in range(n)] for i in range(n)])

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.rows), len(self.rows[0])

    @property
    def T(self) -> Matrix:
        return Matrix(tuple(zip(*self.rows)))

    def _same_shape(self, other: Matrix) -> None:
        if not isinstance(other, Matrix):
            raise CalcError("cannot mix matrix and scalar in + or -")
        if self.shape != other.shape:
            raise CalcError(f"shape mismatch {self.shape} vs {other.shape}")

    def __add__(self, other):
        self._same_shape(other)
        return Matrix.of([[a + b for a, b in zip(r, s)]
                          for r, s in zip(self.rows, other.rows)])

    def __sub__(self, other):
        self._same_shape(other)
        return self + other * Fraction(-1)

    def __mul__(self, other):
        if isinstance(other, Fraction):
            return Matrix.of([[x * other for x in row] for row in self.rows])
        if self.shape[1] != other.shape[0]:
            raise CalcError(f"cannot multiply {self.shape} by {other.shape}")
        columns = other.T.rows
        return Matrix.of([[sum(map(mul, row, col)) for col in columns]
                          for row in self.rows])

    __rmul__ = __mul__

    def __pow__(self, exponent: int) -> Matrix:
        self.require_square()
        base = self if exponent >= 0 else self.inverse()
        result = Matrix.identity(self.shape[0])
        for bit in bin(abs(exponent))[2:]:
            result = result * result
            if bit == "1":
                result = result * base
        return result

    def require_square(self) -> None:
        if self.shape[0] != self.shape[1]:
            raise CalcError("matrix is not square")

    def echelon(self) -> tuple[Matrix, list[int], Fraction]:
        """Reduced row echelon form, pivot columns and determinant factor."""
        work = [list(row) for row in self.rows]
        pivots: list[int] = []
        factor = Fraction(1)
        for col in range(self.shape[1]):
            r = len(pivots)
            found = next((i for i in range(r, len(work)) if work[i][col]), None)
            if found is None:
                continue
            if found != r:
                work[r], work[found] = work[found], work[r]
                factor = -factor
            lead = work[r][col]
            factor *= lead
            work[r] = [x / lead for x in work[r]]
            for i, row in enumerate(work):
                if i != r and row[col]:
                    work[i] = [a - row[col] * b for a, b in zip(row, work[r])]
            pivots.append(col)
        return Matrix.of(work), pivots, factor

    def rank(self) -> int:
        return len(self.echelon()[1])

    def det(self) -> Fraction:
        self.require_square()
        _, pivots, factor = self.echelon()
        return factor if len(pivots) == self.shape[0] else Fraction(0)

    def inverse(self) -> Matrix:
        self.require_square()
        n = self.shape[0]
        augmented = Matrix(tuple(r + s for r, s in
                                 zip(self.rows, Matrix.identity(n).rows)))
        reduced, pivots, _ = augmented.echelon()
        if pivots[:n] != list(range(n)):
            raise CalcError("matrix is singular")
        return Matrix(tuple(row[n:] for row in reduced.rows))

    def trace(self) -> Fraction:
        self.require_square()
        return sum((row[i] for i, row in enumerate(self.rows)), Fraction(0))

    def null_space(self) -> list[list[Fraction]]:
        reduced, pivots, _ = self.echelon()
        basis = []
        for free in (c for c in range(self.shape[1]) if c not in pivots):
            vector = [Fraction(0)] * self.shape[1]
            vector[free] = Fraction(1)
            for row, col in zip(reduced.rows, pivots):
                vector[col] = -row[free]
            basis.append(vector)
        return basis

    def __str__(self) -> str:
        cells = [[str(x) for x in row] for row in self.rows]
        widths = [max(map(len, column)) for column in zip(*cells)]
        return "\n".join(
            "  [ " + "  ".join(c.rjust(w) for c, w in zip(row, widths)) + " ]"
            for row in cells)


Value = Matrix | Fraction
TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_]\w*)|(\S))")


def scalar(value: Value) -> Fraction:
    if isinstance(value, Matrix):
        raise CalcError("expected a scalar")
    return value


def matrix(value: Value) -> Matrix:
    if not isinstance(value, Matrix):
        raise CalcError("expected a matrix")
    return value


def identity_of(value: Value) -> Matrix:
    size = scalar(value)
    if size.denominator != 1 or not 1 <= size <= MAX_SIZE:
        raise CalcError("bad identity size")
    return Matrix.identity(int(size))


def null_matrix(value: Value) -> Value:
    basis = matrix(value).null_space()
    return Matrix.of(basis).T if basis else Fraction(0)


FUNCTIONS = {
    "det": lambda v: matrix(v).det(),
    "rank": lambda v: Fraction(matrix(v).rank()),
    "inv": lambda v: matrix(v).inverse(),
    "tr": lambda v: matrix(v).trace(),
    "rref": lambda v: matrix(v).echelon()[0],
    "I": identity_of,
    "null": null_matrix,
}


class Parser:
    """Precedence-climbing evaluator that computes while it parses."""

    BINDING = {"+": 1, "-": 1, "*": 2, "/": 2}

    def __init__(self, text: str, env: dict[str, Value]) -> None:
        self.tokens = [m.group(m.lastindex) for m in TOKEN.finditer(text)]
        self.pos = 0
        self.env = env

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self, expected: str | None = None) -> str:
        token = self.peek()
        if token is None:
            raise CalcError("unexpected end of input")
        if expected is not None and token != expected:
            raise CalcError(f"expected {expected!r}, found {token!r}")
        self.pos += 1
        return token

    def parse(self) -> Value:
        value = self.expression(1)
        if self.peek() is not None:
            raise CalcError(f"unexpected {self.peek()!r}")
        return value

    def expression(self, floor: int) -> Value:
        left = self.unary()
        while (op := self.peek()) in self.BINDING and self.BINDING[op] >= floor:
            self.take()
            left = self.apply(op, left, self.expression(self.BINDING[op] + 1))
        return left

    @staticmethod
    def apply(op: str, a: Value, b: Value) -> Value:
        if op == "/":
            divisor = scalar(b)
            if not divisor:
                raise CalcError("division by zero")
            return a * (1 / divisor)
        if op == "*":
            return a * b
        if isinstance(a, Matrix) or isinstance(b, Matrix):
            left = matrix(a)
            return left + b if op == "+" else left - b
        return a + b if op == "+" else a - b

    def unary(self) -> Value:
        if self.peek() == "-":
            self.take()
            return self.unary() * Fraction(-1)
        value = self.atom()
        while self.peek() in ("'", "^"):
            if self.take() == "'":
                value = matrix(value).T
                continue
            sign = -1 if self.peek() == "-" and self.take() else 1
            power = scalar(self.atom())
            if power.denominator != 1 or power > 64:
                raise CalcError("exponent must be a small integer")
            if isinstance(value, Matrix):
                value = value ** (sign * int(power))
            elif sign < 0 and not value:
                raise CalcError("division by zero")
            else:
                value = value ** (sign * int(power))
        return value

    def atom(self) -> Value:
        token = self.take()
        if token[0].isdigit():
            return Fraction(token)
        if token == "(":
            value = self.expression(1)
            self.take(")")
            return value
        if token == "[":
            return self.literal()
        if token in FUNCTIONS:
            self.take("(")
            argument = self.expression(1)
            self.take(")")
            return FUNCTIONS[token](argument)
        if token in self.env:
            return self.env[token]
        raise CalcError(f"unknown name {token!r}")

    def literal(self) -> Matrix:
        rows: list[list[Fraction]] = [[]]
        while (token := self.peek()) != "]":
            if token == ";":
                self.take()
                rows.append([])
            elif token == ",":
                self.take()
            else:
                rows[-1].append(self.entry())
        self.take("]")
        return Matrix.of(rows)

    def entry(self) -> Fraction:
        """A literal entry is [-]number[/number]; no arbitrary expressions."""
        sign = 1
        if self.peek() == "-":
            self.take()
            sign = -1
        value = scalar(self.atom())
        if self.peek() == "/":
            self.take()
            divisor = scalar(self.atom())
            if not divisor:
                raise CalcError("division by zero")
            value /= divisor
        return sign * value


TERM = re.compile(r"([+-]?)(\d+(?:/\d+)?)?\*?([a-z]\w*)?")


def parse_side(text: str) -> tuple[dict[str, Fraction], Fraction]:
    coefficients: dict[str, Fraction] = {}
    constant = Fraction(0)
    compact = text.replace(" ", "")
    position = 0
    while position < len(compact):
        found = TERM.match(compact, position)
        sign, number, name = found.groups()
        if not (number or name) or (position and not sign):
            raise CalcError(f"bad term near {compact[position:]!r}")
        value = Fraction(number or 1) * (-1 if sign == "-" else 1)
        if name:
            coefficients[name] = coefficients.get(name, 0) + value
        else:
            constant += value
        position = found.end()
    if not compact:
        raise CalcError("empty side of equation")
    return coefficients, constant


def solve(system: str) -> list[str]:
    equations = []
    for part in system.split(";"):
        if part.count("=") != 1:
            raise CalcError(f"not an equation: {part.strip()!r}")
        (left, lc), (right, rc) = map(parse_side, part.split("="))
        merged = {n: left.get(n, 0) - right.get(n, 0) for n in left | right}
        equations.append((merged, rc - lc))
    names = sorted(reduce(lambda acc, eq: acc | eq[0].keys(), equations, set()))
    if not names:
        raise CalcError("no variables")
    table = Matrix.of([[eq.get(n, 0) for n in names] + [rhs]
                       for eq, rhs in equations])
    reduced, pivots, _ = table.echelon()
    if len(names) in pivots:
        return ["no solution (inconsistent system)"]
    free = [n for i, n in enumerate(names) if i not in pivots]
    lines = []
    for row, col in zip(reduced.rows, pivots):
        text = str(row[-1])
        for i, name in enumerate(names):
            if i != col and row[i]:
                sign = "-" if row[i] > 0 else "+"
                size = abs(row[i])
                text += f" {sign} {'' if size == 1 else str(size) + '*'}{name}"
        lines.append(f"{names[col]} = {text}")
    if free:
        lines.append(f"free: {', '.join(free)}")
    return lines


def show(label: str, value: Value) -> None:
    if isinstance(value, Matrix):
        rows, cols = value.shape
        print(f"{label} ({rows}x{cols}):\n{value}")
    else:
        print(f"{label} = {value}")


def execute(line: str, env: dict[str, Value]) -> None:
    if line.startswith("solve "):
        print("solve:", line[6:])
        for result in solve(line[6:]):
            print("  " + result)
        return
    assignment = re.fullmatch(r"([A-Za-z_]\w*)\s*=\s*(.+)", line)
    if assignment:
        name, body = assignment.groups()
        if name in FUNCTIONS:
            raise CalcError(f"{name} is reserved")
        env[name] = Parser(body, env).parse()
        show(name, env[name])
    else:
        show(line, Parser(line, env).parse())


def main() -> int:
    env: dict[str, Value] = {}
    failures = 0
    for number, raw in enumerate(sys.stdin.read().splitlines(), 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            execute(line, env)
        except CalcError as error:
            failures += 1
            print(f"error on line {number}: {error}")
        except ZeroDivisionError:
            failures += 1
            print(f"error on line {number}: division by zero")
        except RecursionError:
            failures += 1
            print(f"error on line {number}: expression nested too deeply")
    print(f"{len(env)} variable(s), {failures} error(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
