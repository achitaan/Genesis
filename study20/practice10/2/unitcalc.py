"""Unit-aware calculator.

Input is one statement per line ('#' starts a comment):

    EXPR                  evaluate and print
    EXPR -> UNIT          evaluate and convert to UNIT
    let NAME = EXPR       bind a variable
    unit NAME = EXPR      define a new unit
    assert EXPR == EXPR   compare two quantities (relative tolerance 1e-6)
    dim EXPR              print the dimension of an expression
    digits N              set the number of significant digits (1..15)
    vars                  list variables

A number followed directly by a unit ("3 m", "9.81 m/s^2") is a product that
binds tighter than explicit '*' and '/', so "6 m / 2 s" means (6 m)/(2 s).
In that position a name is read as a unit first, so "10 m" stays ten metres
even after "let m = ...".
"""

from __future__ import annotations

import math
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from fractions import Fraction

BASE_SYMBOLS = ("m", "kg", "s", "A", "K", "mol", "cd")
Dimension = tuple[Fraction, ...]
DIMENSIONLESS: Dimension = (Fraction(0),) * len(BASE_SYMBOLS)


class CalcError(Exception):
    """Any problem that should be reported against the current line."""


def format_dimension(dim: Dimension) -> str:
    parts = []
    for symbol, power in zip(BASE_SYMBOLS, dim):
        if power == 1:
            parts.append(symbol)
        elif power != 0:
            exponent = str(power) if power.denominator == 1 else f"({power})"
            parts.append(f"{symbol}^{exponent}")
    return "*".join(parts) or "1"


@dataclass(frozen=True)
class Quantity:
    """A magnitude in SI base units together with its dimension."""

    value: float
    dim: Dimension = DIMENSIONLESS

    def __add__(self, other: Quantity) -> Quantity:
        self._require_same(other, "add")
        return Quantity(self.value + other.value, self.dim)

    def __sub__(self, other: Quantity) -> Quantity:
        self._require_same(other, "subtract")
        return Quantity(self.value - other.value, self.dim)

    def __neg__(self) -> Quantity:
        return Quantity(-self.value, self.dim)

    def __mul__(self, other: Quantity) -> Quantity:
        dim = tuple(a + b for a, b in zip(self.dim, other.dim))
        return Quantity(self.value * other.value, dim)

    def __truediv__(self, other: Quantity) -> Quantity:
        if other.value == 0:
            raise CalcError("division by zero")
        dim = tuple(a - b for a, b in zip(self.dim, other.dim))
        return Quantity(self.value / other.value, dim)

    def __pow__(self, exponent: Quantity) -> Quantity:
        if exponent.dim != DIMENSIONLESS:
            raise CalcError("exponent must be dimensionless")
        power = Fraction(exponent.value).limit_denominator(12)
        if self.dim != DIMENSIONLESS and not math.isclose(power, exponent.value):
            raise CalcError("exponent of a dimensioned value must be a simple fraction")
        if self.value < 0 and not float(exponent.value).is_integer():
            raise CalcError("fractional power of a negative number")
        if self.value == 0 and exponent.value < 0:
            raise CalcError("division by zero")
        dim = tuple(a * power for a in self.dim)
        return Quantity(self.value ** exponent.value, dim)

    def _require_same(self, other: Quantity, verb: str) -> None:
        if self.dim != other.dim:
            raise CalcError(
                f"cannot {verb} {format_dimension(self.dim)} and {format_dimension(other.dim)}"
            )


def base_quantity(symbol: str) -> Quantity:
    index = BASE_SYMBOLS.index(symbol)
    dim = tuple(Fraction(int(i == index)) for i in range(len(BASE_SYMBOLS)))
    return Quantity(1.0, dim)


PREFIXES = {
    "G": 1e9, "M": 1e6, "k": 1e3, "h": 1e2, "d": 1e-1,
    "c": 1e-2, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12,
}


class UnitTable:
    """Named units, with SI prefixes resolved on demand."""

    def __init__(self) -> None:
        self._units: dict[str, Quantity] = {s: base_quantity(s) for s in BASE_SYMBOLS}
        self._prefixable = set(BASE_SYMBOLS) - {"kg"}
        self._units["g"] = Quantity(1e-3, self._units["kg"].dim)
        self._prefixable.add("g")

    def define(self, name: str, quantity: Quantity, prefixable: bool = False) -> None:
        if name in self._units:
            raise CalcError(f"unit '{name}' already exists")
        self._units[name] = quantity
        if prefixable:
            self._prefixable.add(name)

    def lookup(self, name: str) -> Quantity | None:
        if name in self._units:
            return self._units[name]
        prefix, rest = name[:1], name[1:]
        if prefix in PREFIXES and rest in self._prefixable:
            unit = self._units[rest]
            return Quantity(unit.value * PREFIXES[prefix], unit.dim)
        return None


STANDARD_UNITS = [
    ("Hz", "1 / s", True), ("N", "1 kg * m / s^2", True), ("Pa", "1 N / m^2", True),
    ("J", "1 N * m", True), ("W", "1 J / s", True), ("C", "1 A * s", True),
    ("V", "1 W / A", True), ("ohm", "1 V / A", True), ("F", "1 C / V", True),
    ("L", "0.001 m^3", True), ("min", "60 s", False), ("h", "60 min", False),
    ("day", "24 h", False), ("inch", "2.54 cm", False), ("ft", "12 inch", False),
    ("mile", "5280 ft", False), ("lb", "0.45359237 kg", False),
    ("bar", "100000 Pa", True), ("atm", "101325 Pa", False),
    ("eV", "1.602176634e-19 J", True), ("cal", "4.184 J", True),
]


@dataclass(frozen=True)
class Token:
    kind: str
    text: str


TOKEN_PATTERN = re.compile(
    r"\s*(?:(?P<number>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+)"
    r"|(?P<name>[A-Za-z_]\w*)"
    r"|(?P<op>->|==|[-+*/^(),=])"
    r"|(?P<bad>\S))"
)


def tokenize(text: str) -> Iterator[Token]:
    for match in TOKEN_PATTERN.finditer(text):
        kind = match.lastgroup
        if kind is None:
            continue
        if kind == "bad":
            raise CalcError(f"unexpected character '{match[kind]}'")
        yield Token(kind, match[kind])


def _dimensionless(fn: Callable[[float], float], name: str) -> Callable[[Quantity], Quantity]:
    def wrapper(x: Quantity) -> Quantity:
        if x.dim != DIMENSIONLESS:
            raise CalcError(f"{name} needs a dimensionless argument")
        try:
            return Quantity(fn(x.value))
        except (ValueError, OverflowError) as exc:
            raise CalcError(f"{name}: math domain or range error") from exc

    return wrapper


def _extreme(pick: Callable) -> Callable[..., Quantity]:
    def wrapper(first: Quantity, *rest: Quantity) -> Quantity:
        for other in rest:
            first._require_same(other, "compare")
        return pick((first, *rest), key=lambda q: q.value)

    return wrapper


FUNCTIONS: dict[str, Callable[..., Quantity]] = {
    "sqrt": lambda x: x ** Quantity(0.5),
    "abs": lambda x: Quantity(abs(x.value), x.dim),
    "min": _extreme(min),
    "max": _extreme(max),
    "degC": lambda x: Quantity(_dimensionless(float, "degC")(x).value + 273.15,
                               base_quantity("K").dim),
    **{name: _dimensionless(getattr(math, name), name)
       for name in ("sin", "cos", "tan", "exp", "log", "log10", "atan")},
}

CONSTANTS_SOURCE = [
    ("pi", repr(math.pi)),
    ("deg", repr(math.pi / 180)),
    ("c0", "299792458 m / s"),
    ("g0", "9.80665 m / s^2"),
    ("R", "8.314462618 J / (mol * K)"),
]


class Parser:
    """Recursive-descent evaluator over a token list."""

    def __init__(self, tokens: list[Token], session: Session) -> None:
        self.tokens = tokens
        self.pos = 0
        self.session = session

    def peek(self) -> str | None:
        return self.tokens[self.pos].text if self.pos < len(self.tokens) else None

    def next(self) -> Token:
        if self.pos >= len(self.tokens):
            raise CalcError("unexpected end of line")
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def expect(self, text: str) -> None:
        token = self.next()
        if token.text != text:
            raise CalcError(f"expected '{text}' but found '{token.text}'")

    def finish(self) -> None:
        if self.peek() is not None:
            raise CalcError(f"unexpected '{self.peek()}'")

    def expression(self) -> Quantity:
        result = self.term()
        while self.peek() in ("+", "-"):
            if self.next().text == "+":
                result = result + self.term()
            else:
                result = result - self.term()
        return result

    def term(self) -> Quantity:
        result = self.juxtaposition()
        while self.peek() in ("*", "/"):
            if self.next().text == "*":
                result = result * self.juxtaposition()
            else:
                result = result / self.juxtaposition()
        return result

    def juxtaposition(self) -> Quantity:
        result = self.unary()
        while self.pos < len(self.tokens) and self.tokens[self.pos].kind == "name":
            result = result * self.power(unit_first=True)
        return result

    def unary(self) -> Quantity:
        if self.peek() == "-":
            self.next()
            return -self.unary()
        return self.power()

    def power(self, unit_first: bool = False) -> Quantity:
        base = self.atom(unit_first)
        if self.peek() == "^":
            self.next()
            return base ** self.unary()
        return base

    def atom(self, unit_first: bool = False) -> Quantity:
        token = self.next()
        if token.kind == "number":
            return Quantity(float(token.text))
        if token.text == "(":
            inner = self.expression()
            self.expect(")")
            return inner
        if token.kind != "name":
            raise CalcError(f"unexpected '{token.text}'")
        if token.text in FUNCTIONS and self.peek() == "(":
            return self.call(token.text)
        if unit_first and (unit := self.session.units.lookup(token.text)) is not None:
            return unit
        return self.session.resolve(token.text)

    def call(self, name: str) -> Quantity:
        self.expect("(")
        args = [self.expression()]
        while self.peek() == ",":
            self.next()
            args.append(self.expression())
        self.expect(")")
        try:
            return FUNCTIONS[name](*args)
        except TypeError as exc:
            raise CalcError(f"wrong number of arguments for {name}") from exc


@dataclass
class Session:
    units: UnitTable = field(default_factory=UnitTable)
    variables: dict[str, Quantity] = field(default_factory=dict)
    constants: dict[str, Quantity] = field(default_factory=dict)
    digits: int = 6

    def __post_init__(self) -> None:
        for name, source, prefixable in STANDARD_UNITS:
            self.units.define(name, self.evaluate(source), prefixable)
        for name, source in CONSTANTS_SOURCE:
            self.constants[name] = self.evaluate(source)

    def resolve(self, name: str) -> Quantity:
        for table in (self.variables, self.constants):
            if name in table:
                return table[name]
        unit = self.units.lookup(name)
        if unit is None:
            raise CalcError(f"unknown name '{name}'")
        return unit

    def evaluate(self, source: str) -> Quantity:
        parser = Parser(list(tokenize(source)), self)
        result = parser.expression()
        parser.finish()
        return result

    def show(self, quantity: Quantity) -> str:
        number = f"{quantity.value:.{self.digits}g}"
        if quantity.dim == DIMENSIONLESS:
            return number
        return f"{number} {format_dimension(quantity.dim)}"

    def check_new_name(self, name: str) -> None:
        if not name.isidentifier():
            raise CalcError(f"'{name}' is not a valid name")
        if name in self.constants or name in FUNCTIONS:
            raise CalcError(f"'{name}' is reserved")

    def execute(self, line: str) -> str | None:
        keyword, _, rest = line.partition(" ")
        rest = rest.strip()
        match keyword:
            case "let" | "unit":
                return self._bind(keyword, rest)
            case "assert":
                return self._assert(rest)
            case "dim":
                return f"dim {rest} : {format_dimension(self.evaluate(rest).dim)}"
            case "digits":
                if not rest.isdecimal() or not 1 <= int(rest) <= 15:
                    raise CalcError("digits needs an integer from 1 to 15")
                self.digits = int(rest)
                return None
            case "vars" if not rest:
                listing = [f"  {k} = {self.show(v)}" for k, v in sorted(self.variables.items())]
                return "\n".join(["variables:", *listing])
        source, arrow, target = line.partition("->")
        value = self.evaluate(source)
        if not arrow:
            return f"{source.strip()} = {self.show(value)}"
        return self._convert(source.strip(), value, target.strip())

    def _bind(self, keyword: str, rest: str) -> str:
        name, equals, source = (part.strip() for part in rest.partition("="))
        if not equals or not source:
            raise CalcError(f"usage: {keyword} NAME = EXPR")
        self.check_new_name(name)
        value = self.evaluate(source)
        if keyword == "unit":
            if value.value == 0:
                raise CalcError("a unit cannot be zero")
            self.units.define(name, value)
        else:
            self.variables[name] = value
        return f"{keyword} {name} = {self.show(value)}"

    def _convert(self, label: str, value: Quantity, target: str) -> str:
        unit = self.evaluate(target)
        if unit.dim != value.dim:
            raise CalcError(
                f"cannot convert {format_dimension(value.dim)} to {format_dimension(unit.dim)}"
            )
        return f"{label} = {(value / unit).value:.{self.digits}g} {target}"

    def _assert(self, rest: str) -> str:
        left, equals, right = rest.partition("==")
        if not equals:
            raise CalcError("usage: assert EXPR == EXPR")
        a, b = self.evaluate(left), self.evaluate(right)
        a._require_same(b, "compare")
        if math.isclose(a.value, b.value, rel_tol=1e-6, abs_tol=1e-12):
            return f"ok: {rest}"
        return f"FAILED: {rest}  ({self.show(a)} vs {self.show(b)})"


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            output = session.execute(line)
        except CalcError as exc:
            output = f"line {number}: {exc}"
        except OverflowError:
            output = f"line {number}: numeric overflow"
        except RecursionError:
            output = f"line {number}: expression is nested too deeply"
        if output is not None:
            print(output)


if __name__ == "__main__":
    main()
