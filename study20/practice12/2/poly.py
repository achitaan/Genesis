"""A calculator for sparse multivariate polynomials over the rationals.

    let NAME = EXPR          define a polynomial
    print EXPR               evaluate and print
    diff EXPR ; VAR          partial derivative
    divide EXPR ; EXPR       quotient and remainder (multivariate division)
    gcd EXPR ; EXPR          monic greatest common divisor (one variable)
    factor EXPR              content, repeated factors and rational roots
    eval EXPR ; x=1, y=2/3   substitute numbers or polynomials
    info EXPR                degree, terms, variables
    order lex|grlex          monomial order used for printing and division

Expressions use + - * / ^ and parentheses.  Division inside an expression has
to be exact.  Names that are not defined are variables.
"""

from __future__ import annotations

import math
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from fractions import Fraction
from functools import total_ordering

MAX_EXPONENT = 64


class PolyError(Exception):
    """A mathematical or syntactic problem in one command."""


# --------------------------------------------------------------------------
# Monomials and polynomials


@total_ordering
class Monomial:
    """A product of variable powers, ordered by the current ``order``."""

    __slots__ = ("powers",)
    order = "grlex"

    def __init__(self, powers: Iterable[tuple[str, int]] = ()) -> None:
        self.powers = tuple(sorted((v, e) for v, e in powers if e))

    @property
    def degree(self) -> int:
        return sum(exponent for _, exponent in self.powers)

    def exponent(self, variable: str) -> int:
        return dict(self.powers).get(variable, 0)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Monomial) and self.powers == other.powers

    def __hash__(self) -> int:
        return hash(self.powers)

    def __lt__(self, other: Monomial) -> bool:
        if Monomial.order == "grlex" and self.degree != other.degree:
            return self.degree < other.degree
        for variable in sorted({v for v, _ in self.powers + other.powers}):
            mine, theirs = self.exponent(variable), other.exponent(variable)
            if mine != theirs:
                return mine < theirs
        return False

    def __mul__(self, other: Monomial) -> Monomial:
        merged = defaultdict(int, self.powers)
        for variable, exponent in other.powers:
            merged[variable] += exponent
        return Monomial(merged.items())

    def divide(self, other: Monomial) -> Monomial | None:
        """The quotient, or None when ``other`` does not divide this."""
        remaining = defaultdict(int, self.powers)
        for variable, exponent in other.powers:
            remaining[variable] -= exponent
        if any(exponent < 0 for exponent in remaining.values()):
            return None
        return Monomial(remaining.items())

    def __str__(self) -> str:
        return "*".join(v if e == 1 else f"{v}^{e}" for v, e in self.powers)


ONE = Monomial()


class Polynomial:
    """Immutable mapping from monomials to nonzero coefficients."""

    __slots__ = ("terms",)

    def __init__(self, terms: Mapping[Monomial, Fraction]) -> None:
        self.terms = {m: c for m, c in terms.items() if c}

    @classmethod
    def constant(cls, value: Fraction | int) -> Polynomial:
        return cls({ONE: Fraction(value)})

    @classmethod
    def variable(cls, name: str) -> Polynomial:
        return cls({Monomial([(name, 1)]): Fraction(1)})

    # Inspection

    def __bool__(self) -> bool:
        return bool(self.terms)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Polynomial) and self.terms == other.terms

    @property
    def variables(self) -> list[str]:
        return sorted({v for monomial in self.terms for v, _ in monomial.powers})

    @property
    def degree(self) -> int:
        return max((monomial.degree for monomial in self.terms), default=-1)

    @property
    def leading(self) -> tuple[Monomial, Fraction]:
        monomial = max(self.terms)
        return monomial, self.terms[monomial]

    def as_constant(self) -> Fraction | None:
        return None if self.degree > 0 else self.terms.get(ONE, Fraction(0))

    # Arithmetic

    def __add__(self, other: Polynomial) -> Polynomial:
        total = defaultdict(Fraction, self.terms)
        for monomial, coefficient in other.terms.items():
            total[monomial] += coefficient
        return Polynomial(total)

    def __neg__(self) -> Polynomial:
        return self.scaled(Fraction(-1))

    def __sub__(self, other: Polynomial) -> Polynomial:
        return self + -other

    def __mul__(self, other: Polynomial) -> Polynomial:
        total: defaultdict[Monomial, Fraction] = defaultdict(Fraction)
        for left, a in self.terms.items():
            for right, b in other.terms.items():
                total[left * right] += a * b
        return Polynomial(total)

    def __pow__(self, exponent: int) -> Polynomial:
        result, base = Polynomial.constant(1), self
        while exponent:
            if exponent & 1:
                result *= base
            exponent >>= 1
            if exponent:
                base *= base
        return result

    def scaled(self, factor: Fraction) -> Polynomial:
        return Polynomial({m: c * factor for m, c in self.terms.items()})

    def monic(self) -> Polynomial:
        return self.scaled(1 / self.leading[1]) if self else self

    def __divmod__(self, divisor: Polynomial) -> tuple[Polynomial, Polynomial]:
        if not divisor:
            raise PolyError("division by zero")
        lead, lead_coefficient = divisor.leading
        quotient: dict[Monomial, Fraction] = {}
        remainder: dict[Monomial, Fraction] = {}
        rest = self
        while rest:
            monomial, coefficient = rest.leading
            if (shared := monomial.divide(lead)) is None:
                remainder[monomial] = coefficient
                rest -= Polynomial({monomial: coefficient})
            else:
                quotient[shared] = coefficient / lead_coefficient
                rest -= divisor * Polynomial({shared: quotient[shared]})
        return Polynomial(quotient), Polynomial(remainder)

    def exact_quotient(self, divisor: Polynomial) -> Polynomial:
        quotient, remainder = divmod(self, divisor)
        if remainder:
            raise PolyError(f"({self}) is not divisible by ({divisor})")
        return quotient

    # Calculus and substitution

    def derivative(self, variable: str) -> Polynomial:
        step = Monomial([(variable, 1)])
        return Polynomial({
            lowered: c * m.exponent(variable)
            for m, c in self.terms.items() if (lowered := m.divide(step)) is not None})

    def substitute(self, values: Mapping[str, Polynomial]) -> Polynomial:
        total = Polynomial({})
        for monomial, coefficient in self.terms.items():
            term = Polynomial.constant(coefficient)
            for variable, exponent in monomial.powers:
                term *= values.get(variable, Polynomial.variable(variable)) ** exponent
            total += term
        return total

    def __str__(self) -> str:
        text = ""
        for monomial in sorted(self.terms, reverse=True):
            coefficient = self.terms[monomial]
            sign = "-" if coefficient < 0 else "+"
            size, name = abs(coefficient), str(monomial)
            body = "*".join(filter(None, (str(size) if size != 1 or not name else "", name)))
            text += f" {sign} {body}" if text else f"{sign if sign == '-' else ''}{body}"
        return text or "0"


# --------------------------------------------------------------------------
# Algorithms on polynomials in one variable


def only_variable(*polynomials: Polynomial) -> str:
    names = sorted({name for p in polynomials for name in p.variables})
    if len(names) > 1:
        raise PolyError(f"only one variable is supported here, found {', '.join(names)}")
    return names[0] if names else "x"


def gcd(a: Polynomial, b: Polynomial) -> Polynomial:
    only_variable(a, b)
    while b:
        a, b = b, divmod(a, b)[1]
    return a.monic()


def content(polynomial: Polynomial) -> Fraction:
    """Rational c such that polynomial / c has coprime integer coefficients."""
    numerators = (c.numerator for c in polynomial.terms.values())
    denominators = (c.denominator for c in polynomial.terms.values())
    size = Fraction(math.gcd(*numerators), math.lcm(*denominators))
    return size if polynomial.leading[1] > 0 else -size


def squarefree_parts(polynomial: Polynomial, variable: str) -> Iterator[tuple[Polynomial, int]]:
    """Yun's algorithm: yields (squarefree factor, multiplicity)."""
    slope = polynomial.derivative(variable)
    common = gcd(polynomial, slope)
    rest, slope = polynomial.exact_quotient(common), slope.exact_quotient(common)
    multiplicity = 1
    while rest.degree > 0:
        difference = slope - rest.derivative(variable)
        factor = gcd(rest, difference)
        if factor.degree > 0:
            yield factor, multiplicity
        rest = rest.exact_quotient(factor)
        slope = difference.exact_quotient(factor)
        multiplicity += 1


def divisors(number: int) -> list[int]:
    small = [d for d in range(1, math.isqrt(number) + 1) if number % d == 0]
    return sorted({*small, *(number // d for d in small)})


def split_roots(polynomial: Polynomial, variable: str) -> Iterator[Polynomial]:
    """Split off linear factors using the rational root theorem."""
    x = Polynomial.variable(variable)
    rest = polynomial.scaled(1 / content(polynomial))
    if ONE not in rest.terms and rest.degree > 1:
        yield x
        rest = rest.exact_quotient(x)
    first, last = rest.leading[1], rest.terms.get(ONE, Fraction(0))
    if max(abs(first), abs(last)) > 10**10:
        raise PolyError("coefficients are too large to search for roots")
    candidates = sorted({
        Fraction(sign * p, q) for p in divisors(abs(int(last)))
        for q in divisors(int(first)) for sign in (1, -1)})
    for root in candidates:
        if rest.degree > 1 and not rest.substitute({variable: Polynomial.constant(root)}):
            linear = x.scaled(Fraction(root.denominator)) - Polynomial.constant(root.numerator)
            yield linear
            rest = rest.exact_quotient(linear)
    if rest.degree > 0:
        yield rest


def factorize(polynomial: Polynomial) -> str:
    if not polynomial:
        raise PolyError("cannot factor zero")
    variable = only_variable(polynomial)
    parts = [
        (factor, multiplicity)
        for part, multiplicity in squarefree_parts(polynomial, variable)
        for factor in split_roots(part, variable)]
    product = Polynomial.constant(1)
    for factor, multiplicity in parts:
        product *= factor ** multiplicity
    unit = polynomial.exact_quotient(product).as_constant()
    pieces = [f"({f})" + (f"^{m}" if m > 1 else "") for f, m in parts]
    if unit != 1 or not pieces:
        pieces.insert(0, str(unit))
    return " * ".join(pieces)


class Parser:
    """Precedence climbing over + - * / ^ and unary minus."""

    TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z]\w*)|(.))")
    LEVELS: dict[str, tuple[int, Callable[[Polynomial, Polynomial], Polynomial]]] = {
        "+": (1, Polynomial.__add__), "-": (1, Polynomial.__sub__),
        "*": (2, Polynomial.__mul__), "/": (2, Polynomial.exact_quotient),
    }

    def __init__(self, text: str, names: Mapping[str, Polynomial]) -> None:
        self.tokens = [match[0].strip() for match in self.TOKEN.finditer(text.strip())]
        self.tokens.reverse()  # so that the next token is popped from the end
        self.names = names

    def parse(self) -> Polynomial:
        value = self._expression(1)
        if self.tokens:
            raise PolyError(f"unexpected '{self.tokens[-1]}'")
        return value

    def _expression(self, minimum: int) -> Polynomial:
        negative = self._accept("-")
        left = self._power()
        while self.tokens and self.LEVELS.get(self.tokens[-1], (0,))[0] >= max(minimum, 2):
            left = self._combine(left)
        left = -left if negative else left
        while self.tokens and self.LEVELS.get(self.tokens[-1], (0,))[0] >= minimum:
            left = self._combine(left)
        return left

    def _combine(self, left: Polynomial) -> Polynomial:
        level, operation = self.LEVELS[self.tokens.pop()]
        return operation(left, self._expression(level + 1))

    def _power(self) -> Polynomial:
        base = self._atom()
        if self._accept("^"):
            exponent = self.tokens.pop() if self.tokens else ""
            if not exponent.isdecimal() or int(exponent) > MAX_EXPONENT:
                raise PolyError(f"exponent must be a whole number up to {MAX_EXPONENT}")
            return base ** int(exponent)
        return base

    def _accept(self, token: str) -> bool:
        if self.tokens and self.tokens[-1] == token:
            self.tokens.pop()
            return True
        return False

    def _atom(self) -> Polynomial:
        if not self.tokens:
            raise PolyError("expression ends too early")
        token = self.tokens.pop()
        if token[0].isdecimal():
            return Polynomial.constant(Fraction(token))
        if token[0].isalpha():
            return self.names[token] if token in self.names else Polynomial.variable(token)
        if token == "(":
            value = self._expression(1)
            if not self._accept(")"):
                raise PolyError("missing ')'")
            return value
        raise PolyError(f"unexpected '{token}'")


# --------------------------------------------------------------------------
# Commands


class Calculator:
    def __init__(self) -> None:
        self.names: dict[str, Polynomial] = {}

    def parse(self, text: str) -> Polynomial:
        return Parser(text, self.names).parse()

    def execute(self, line: str) -> Iterator[str]:
        verb, _, rest = line.partition(" ")
        arguments = [part.strip() for part in rest.split(";")] if rest.strip() else []
        match verb, arguments:
            case "let", [definition]:
                name, equals, body = map(str.strip, definition.partition("="))
                if not equals or not re.fullmatch(r"[A-Za-z]\w*", name):
                    raise PolyError("expected: let NAME = EXPR")
                self.names[name] = self.parse(body)
                yield f"{name} = {self.names[name]}"
            case "print", [text]:
                yield str(self.parse(text))
            case "diff", [text, variable]:
                if not variable.isidentifier() or variable in self.names:
                    raise PolyError(f"'{variable}' is not a variable")
                yield str(self.parse(text).derivative(variable))
            case "divide", [left, right]:
                quotient, remainder = divmod(self.parse(left), self.parse(right))
                yield f"quotient  {quotient}"
                yield f"remainder {remainder}"
            case "gcd", [left, right]:
                yield str(gcd(self.parse(left), self.parse(right)))
            case "factor", [text]:
                yield factorize(self.parse(text))
            case "eval", [text, bindings]:
                yield str(self.parse(text).substitute(dict(self._bindings(bindings))))
            case "info", [text]:
                yield from self._info(self.parse(text))
            case "order", [("lex" | "grlex") as order]:
                Monomial.order = order
                yield f"order is {order}"
            case _:
                raise PolyError(f"cannot understand '{verb}' with {len(arguments)} arguments")

    def _bindings(self, text: str) -> Iterator[tuple[str, Polynomial]]:
        for binding in text.split(","):
            name, equals, value = map(str.strip, binding.partition("="))
            if not equals or not name.isidentifier():
                raise PolyError(f"bad substitution '{binding.strip()}'")
            yield name, self.parse(value)

    @staticmethod
    def _info(polynomial: Polynomial) -> Iterator[str]:
        yield f"degree {polynomial.degree if polynomial else 'undefined'}"
        yield f"terms {len(polynomial.terms)}"
        yield f"variables {' '.join(polynomial.variables) or 'none'}"
        if polynomial:
            monomial, coefficient = polynomial.leading
            yield f"leading {Polynomial({monomial: coefficient})}"


def main() -> None:
    calculator = Calculator()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        print(f"> {line}")
        try:
            for output in calculator.execute(line):
                print(f"  {output}")
        except PolyError as error:
            print(f"  error on line {number}: {error}")


if __name__ == "__main__":
    main()
