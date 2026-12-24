"""Calculate with polynomials in x, y and z over the integers modulo 10007."""

import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import NamedTuple

PRIME = 10007
MAX_DEGREE = 20
VARIABLES = "xyz"


class CommandError(Exception):
    """A command that fails; the message is what the user sees."""


class Monomial(NamedTuple):
    """A product of powers; the natural tuple order is the printing order, reversed."""

    degree: int
    x: int
    y: int
    z: int

    @classmethod
    def of(cls, x: int = 0, y: int = 0, z: int = 0) -> "Monomial":
        return cls(x + y + z, x, y, z)

    def exponent(self, variable: str) -> int:
        return getattr(self, variable)

    def with_exponent(self, variable: str, exponent: int) -> "Monomial":
        return Monomial.of(**{v: self.exponent(v) for v in VARIABLES} | {variable: exponent})

    def times(self, other: "Monomial") -> "Monomial":
        return Monomial(*(a + b for a, b in zip(self, other)))

    def over(self, other: "Monomial") -> "Monomial | None":
        """Return the quotient, or None if `other` does not divide this."""
        quotient = Monomial(*(a - b for a, b in zip(self, other)))
        return quotient if min(quotient) >= 0 else None

    def __str__(self) -> str:
        powers = ((v, self.exponent(v)) for v in VARIABLES)
        return "*".join(v if e == 1 else f"{v}^{e}" for v, e in powers if e)


ONE = Monomial.of()


class Poly:
    """An immutable polynomial, held as its nonzero coefficients by monomial."""

    def __init__(self, terms: Iterable[tuple[Monomial, int]] = ()) -> None:
        sums: defaultdict[Monomial, int] = defaultdict(int)
        for monomial, coefficient in terms:
            sums[monomial] += coefficient
        self.terms = {m: c % PRIME for m, c in sums.items() if c % PRIME}

    @classmethod
    def constant(cls, value: int) -> "Poly":
        return cls([(ONE, value)])

    @classmethod
    def variable(cls, name: str) -> "Poly":
        return cls([(ONE.with_exponent(name, 1), 1)])

    def __bool__(self) -> bool:
        return bool(self.terms)

    def __add__(self, other: "Poly") -> "Poly":
        return Poly([*self.terms.items(), *other.terms.items()])

    def __neg__(self) -> "Poly":
        return Poly((m, -c) for m, c in self.terms.items())

    def __sub__(self, other: "Poly") -> "Poly":
        return self + -other

    def __mul__(self, other: "Poly") -> "Poly":
        check_degree(self.degree + other.degree if self and other else 0)
        return Poly(
            (m1.times(m2), c1 * c2)
            for m1, c1 in self.terms.items()
            for m2, c2 in other.terms.items()
        )

    def __pow__(self, exponent: int) -> "Poly":
        if self.degree == 0:
            return Poly.constant(pow(self.terms.get(ONE, 0), exponent, PRIME))
        check_degree(self.degree * exponent)
        result = Poly.constant(1)
        for _ in range(exponent):
            result *= self
        return result

    @property
    def degree(self) -> int:
        return max(self.terms, default=ONE).degree

    @property
    def variables(self) -> str:
        return "".join(v for v in VARIABLES if any(m.exponent(v) for m in self.terms))

    def leading(self) -> tuple[Monomial, int]:
        monomial = max(self.terms)
        return monomial, self.terms[monomial]

    def derivative(self, variable: str) -> "Poly":
        return Poly(
            (m.with_exponent(variable, e - 1), c * e)
            for m, c in self.terms.items()
            if (e := m.exponent(variable))
        )

    def substitute(self, variable: str, replacement: "Poly") -> "Poly":
        for monomial in self.terms:
            exponent = monomial.exponent(variable)
            check_degree(monomial.degree - exponent + exponent * replacement.degree)
        # Horner's rule in `variable`, whose coefficients are the other factors.
        by_exponent: defaultdict[int, list[tuple[Monomial, int]]] = defaultdict(list)
        for monomial, coefficient in self.terms.items():
            rest = monomial.with_exponent(variable, 0)
            by_exponent[monomial.exponent(variable)].append((rest, coefficient))
        result = Poly()
        for exponent in range(max(by_exponent, default=0), -1, -1):
            result = result * replacement + Poly(by_exponent[exponent])
        return result

    def __divmod__(self, divisor: "Poly") -> tuple["Poly", "Poly"]:
        if not divisor:
            raise CommandError("division by zero")
        lead, lead_coefficient = divisor.leading()
        inverse = pow(lead_coefficient, -1, PRIME)
        remaining = dict(self.terms)
        quotient, remainder = {}, {}
        while remaining:
            monomial = max(remaining)
            factor = monomial.over(lead)
            if factor is None:
                remainder[monomial] = remaining.pop(monomial)
                continue
            multiplier = quotient[factor] = remaining[monomial] * inverse % PRIME
            for m, c in divisor.terms.items():
                target = factor.times(m)
                value = (remaining.get(target, 0) - multiplier * c) % PRIME
                if value:
                    remaining[target] = value
                else:
                    remaining.pop(target, None)
        return Poly(quotient.items()), Poly(remainder.items())

    def monic(self) -> "Poly":
        if not self:
            return self
        inverse = pow(self.leading()[1], -1, PRIME)
        return Poly((m, c * inverse) for m, c in self.terms.items())

    def __str__(self) -> str:
        text = ""
        for monomial in sorted(self.terms, reverse=True):
            coefficient = self.terms[monomial]
            if coefficient > PRIME // 2:
                coefficient -= PRIME
            if text:
                text += " - " if coefficient < 0 else " + "
            elif coefficient < 0:
                text = "-"
            size = abs(coefficient)
            if monomial == ONE:
                text += str(size)
            else:
                text += str(monomial) if size == 1 else f"{size}*{monomial}"
        return text or "0"


def check_degree(degree: int) -> None:
    if degree > MAX_DEGREE:
        raise CommandError("too large")


def require_univariate(variable: str, *polys: Poly) -> None:
    if any(set(poly.variables) - {variable} for poly in polys):
        raise CommandError("not univariate")


# An expression is parsed completely before anything is evaluated, because
# syntax errors and unknown names take priority over arithmetic errors.
type Store = dict[str, Poly]
type Expression = Callable[[Store], Poly]


@dataclass
class Parser:
    """Recursive-descent parser over the tokens that follow a command word."""

    tokens: list[str]
    position: int = 0
    names: list[str] = field(default_factory=list)  # names read, in order

    @classmethod
    def of(cls, text: str) -> "Parser":
        tokens = re.findall(r"[0-9]+|[^ ]", text)
        if not all(re.fullmatch(r"[0-9]{1,9}|[xyzA-Z+*^()=;-]", token) for token in tokens):
            raise CommandError("syntax")
        return cls(tokens)

    def accept(self, pattern: str) -> str | None:
        """Consume and return the next token if it matches the pattern."""
        if self.position < len(self.tokens):
            token = self.tokens[self.position]
            if re.fullmatch(pattern, token):
                self.position += 1
                return token
        return None

    def expect(self, pattern: str) -> str:
        token = self.accept(pattern)
        if token is None:
            raise CommandError("syntax")
        return token

    def variable(self) -> str:
        return self.expect("[xyz]")

    def name(self) -> str:
        return self.expect("[A-Z]")

    def end(self) -> None:
        if self.position < len(self.tokens):
            raise CommandError("syntax")

    def expression(self) -> Expression:
        result = self._product()
        while operator := self.accept("[+-]"):
            result = self._sum(result, operator, self._product())
        return result

    @staticmethod
    def _sum(left: Expression, operator: str, right: Expression) -> Expression:
        if operator == "+":
            return lambda store: left(store) + right(store)
        return lambda store: left(store) - right(store)

    def _product(self) -> Expression:
        factors = [self._factor()]
        while self.accept(r"\*"):
            factors.append(self._factor())

        def evaluate(store: Store) -> Poly:
            result = factors[0](store)
            for factor in factors[1:]:
                result *= factor(store)
            return result

        return evaluate

    def _factor(self) -> Expression:
        if self.accept("-"):
            operand = self._factor()
            return lambda store: -operand(store)
        base = self._atom()
        if self.accept(r"\^"):
            exponent = int(self.expect("[0-9]+"))
            return lambda store: base(store) ** exponent
        return base

    def _atom(self) -> Expression:
        if self.accept(r"\("):
            inner = self.expression()
            self.expect(r"\)")
            return inner
        token = self.expect("[0-9]+|[xyzA-Z]")
        if token.isdigit():
            number = Poly.constant(int(token))
            return lambda store: number
        if token in VARIABLES:
            variable = Poly.variable(token)
            return lambda store: variable
        self.names.append(token)
        return lambda store: store[token]


class Calculator:
    def __init__(self) -> None:
        self.store: Store = {}

    def let(self, parser: Parser) -> str:
        name = parser.name()
        parser.expect("=")
        [value] = self._values(parser, 1)
        self.store[name] = value
        return f"{name} = {value}"

    def show(self, parser: Parser) -> str:
        [value] = self._values(parser, 1)
        return str(value)

    def diff(self, parser: Parser) -> str:
        variable = parser.variable()
        [value] = self._values(parser, 1)
        return str(value.derivative(variable))

    def put(self, parser: Parser) -> str:
        variable = parser.variable()
        value, replacement = self._values(parser, 2)
        return str(value.substitute(variable, replacement))

    def div(self, parser: Parser) -> str:
        dividend, divisor = self._values(parser, 2)
        quotient, remainder = divmod(dividend, divisor)
        return f"quotient {quotient}\nremainder {remainder}"

    def gcd(self, parser: Parser) -> str:
        variable = parser.variable()
        a, b = self._values(parser, 2)
        require_univariate(variable, a, b)
        while b:
            a, b = b, divmod(a, b)[1]
        return str(a.monic())

    def roots(self, parser: Parser) -> str:
        variable = parser.variable()
        [value] = self._values(parser, 1)
        require_univariate(variable, value)
        if not value:
            return "all"
        coefficients = [0] * (value.degree + 1)  # highest power first
        for monomial, coefficient in value.terms.items():
            coefficients[value.degree - monomial.degree] = coefficient
        found = []
        for root in range(PRIME):
            if multiplicity := root_multiplicity(coefficients, root):
                found.append(f"{root}:{multiplicity}")
        return " ".join(found) or "none"

    def info(self, parser: Parser) -> str:
        [value] = self._values(parser, 1)
        return f"degree {value.degree} terms {len(value.terms)} vars {value.variables or '-'}"

    def drop(self, parser: Parser) -> str:
        name = parser.name()
        parser.end()
        self._require_stored([name])
        del self.store[name]
        return f"dropped {name}"

    def listing(self, parser: Parser) -> str:
        parser.end()
        lines = [f"{name} = {value}" for name, value in sorted(self.store.items())]
        return "\n".join(lines) or "empty"

    def _values(self, parser: Parser, count: int) -> list[Poly]:
        """Read `count` expressions separated by `;` to the line's end; evaluate them."""
        expressions = [parser.expression()]
        for _ in range(count - 1):
            parser.expect(";")
            expressions.append(parser.expression())
        parser.end()
        self._require_stored(parser.names)
        return [evaluate(self.store) for evaluate in expressions]

    def _require_stored(self, names: Iterable[str]) -> None:
        for name in names:
            if name not in self.store:
                raise CommandError(f"unknown name {name}")


def root_multiplicity(coefficients: list[int], root: int) -> int:
    """Count how often (variable - root) divides a nonzero polynomial."""
    multiplicity = 0
    while True:
        # Synthetic division: the last running value is the remainder.
        value = 0
        quotient = []
        for coefficient in coefficients:
            value = (value * root + coefficient) % PRIME
            quotient.append(value)
        if quotient.pop() != 0:
            return multiplicity
        multiplicity += 1
        coefficients = quotient


COMMANDS = {
    "let": Calculator.let,
    "show": Calculator.show,
    "diff": Calculator.diff,
    "put": Calculator.put,
    "div": Calculator.div,
    "gcd": Calculator.gcd,
    "roots": Calculator.roots,
    "info": Calculator.info,
    "drop": Calculator.drop,
    "list": Calculator.listing,
}


def execute(calculator: Calculator, line: str) -> str:
    command, _, rest = line.partition(" ")
    if command not in COMMANDS:
        raise CommandError("unknown command")
    return COMMANDS[command](calculator, Parser.of(rest))


def main() -> None:
    calculator = Calculator()
    for line in sys.stdin:
        if not (line := line.strip()):
            continue
        try:
            print(execute(calculator, line))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
