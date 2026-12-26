"""Exact polynomial algebra in one variable, x, over the rational numbers.

Statements:
    name = EXPR            define a polynomial
    show EXPR              expand and print
    divide EXPR by EXPR    quotient and remainder
    gcd EXPR and EXPR      monic greatest common divisor
    diff EXPR              derivative
    integral EXPR from A to B
    value EXPR at A
    factor EXPR            rational linear factors and what is left over
    names                  list the definitions

Expressions use + - * / ^ and parentheses; '2x' and '3(x+1)' multiply.
Division inside an expression is only allowed by a non-zero constant.
"""

from __future__ import annotations

import re
import sys
from fractions import Fraction
from itertools import zip_longest
from math import gcd, lcm

MAX_DEGREE = 200


class AlgebraError(ValueError):
    pass


class Poly:
    """An immutable polynomial; coefficients run from the constant term up."""

    __slots__ = ("coefficients",)

    def __init__(self, coefficients=()):
        trimmed = [Fraction(c) for c in coefficients]
        while trimmed and trimmed[-1] == 0:
            trimmed.pop()
        self.coefficients = tuple(trimmed)

    @property
    def degree(self) -> int:
        """The degree, with -1 standing for the zero polynomial."""
        return len(self.coefficients) - 1

    @property
    def lead(self) -> Fraction:
        return self.coefficients[-1] if self.coefficients else Fraction(0)

    def __bool__(self):
        return bool(self.coefficients)

    def __eq__(self, other):
        return isinstance(other, Poly) and self.coefficients == other.coefficients

    def __hash__(self):
        return hash(self.coefficients)

    def __add__(self, other: Poly) -> Poly:
        pairs = zip_longest(self.coefficients, other.coefficients, fillvalue=0)
        return Poly(a + b for a, b in pairs)

    def __neg__(self) -> Poly:
        return Poly(-c for c in self.coefficients)

    def __sub__(self, other: Poly) -> Poly:
        return self + -other

    def __mul__(self, other: Poly) -> Poly:
        if not self or not other:
            return Poly()
        if self.degree + other.degree > MAX_DEGREE:
            raise AlgebraError(f"result would exceed degree {MAX_DEGREE}")
        product = [Fraction(0)] * (self.degree + other.degree + 1)
        for i, a in enumerate(self.coefficients):
            for j, b in enumerate(other.coefficients):
                product[i + j] += a * b
        return Poly(product)

    def __pow__(self, exponent: int) -> Poly:
        if exponent > MAX_DEGREE:
            raise AlgebraError(f"exponent {exponent} is too large")
        result = Poly([1])
        for _ in range(exponent):
            result *= self
        return result

    def __divmod__(self, divisor: Poly) -> tuple[Poly, Poly]:
        if not divisor:
            raise AlgebraError("division by the zero polynomial")
        remainder = list(self.coefficients)
        quotient = [Fraction(0)] * max(0, self.degree - divisor.degree + 1)
        for shift in reversed(range(len(quotient))):
            factor = remainder[shift + divisor.degree] / divisor.lead
            quotient[shift] = factor
            for i, c in enumerate(divisor.coefficients):
                remainder[shift + i] -= factor * c
        return Poly(quotient), Poly(remainder)

    def __call__(self, point: Fraction) -> Fraction:
        value = Fraction(0)
        for c in reversed(self.coefficients):
            value = value * point + c
        return value

    def monic(self) -> Poly:
        return Poly(c / self.lead for c in self.coefficients)

    def derivative(self) -> Poly:
        return Poly(power * c for power, c in enumerate(self.coefficients) if power)

    def antiderivative(self) -> Poly:
        return Poly([0, *(c / (power + 1) for power, c in enumerate(self.coefficients))])

    def __str__(self):
        if not self:
            return "0"
        text = ""
        for power in range(self.degree, -1, -1):
            c = self.coefficients[power]
            if c == 0:
                continue
            if text:
                text += " - " if c < 0 else " + "
            elif c < 0:
                text += "-"
            size = abs(c)
            if power == 0:
                text += str(size)
                continue
            if size != 1:
                text += str(size) if size.denominator == 1 else f"({size})"
            text += "x" if power == 1 else f"x^{power}"
        return text


X = Poly([0, 1])


def poly_gcd(a: Poly, b: Poly) -> Poly:
    while b:
        a, b = b, divmod(a, b)[1]
    return a.monic() if a else a


def divisors(n: int) -> list[int]:
    small = [d for d in range(1, int(n**0.5) + 1) if n % d == 0]
    return sorted({*small, *(n // d for d in small)})


def find_rational_root(p: Poly) -> Fraction | None:
    """Apply the rational root theorem to a non-constant polynomial."""
    if p.coefficients[0] == 0:
        return Fraction(0)
    scale = lcm(*(c.denominator for c in p.coefficients))
    whole = [int(c * scale) for c in p.coefficients]
    content = gcd(*whole)
    first, last = abs(whole[0]) // content, abs(whole[-1]) // content
    if max(first, last) > 10**10:
        raise AlgebraError("coefficients are too large to factor")
    for q in divisors(last):
        for r in divisors(first):
            for candidate in (Fraction(r, q), Fraction(-r, q)):
                if p(candidate) == 0:
                    return candidate
    return None


def factor(p: Poly) -> str:
    if p.degree < 1:
        return str(p)
    roots: dict[Fraction, int] = {}
    rest = p.monic()
    while rest.degree > 0 and (root := find_rational_root(rest)) is not None:
        roots[root] = roots.get(root, 0) + 1
        rest = divmod(rest, X - Poly([root]))[0]
    pieces = [] if p.lead == 1 else [f"({p.lead})" if p.lead.denominator > 1 else str(p.lead)]
    for root, times in sorted(roots.items()):
        base = "x" if root == 0 else f"({X - Poly([root])})"
        pieces.append(base if times == 1 else f"{base}^{times}")
    if rest.degree > 0:
        pieces.append(f"({rest})")
    return " * ".join(pieces)


TOKEN = re.compile(r"\s*(?:(\d+)|([A-Za-z]\w*)|([-+*/^()]))")


def tokenize(text: str) -> list[str]:
    tokens, position = [], 0
    text = text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise AlgebraError(f"unexpected character '{text[position:].lstrip()[0]}'")
        tokens.append(match[0].strip())
        position = match.end()
    return tokens


class Parser:
    """Recursive descent: sum -> product -> signed -> power -> atom."""

    def __init__(self, text: str, names: dict[str, Poly]):
        self.tokens = tokenize(text)
        self.names = names
        self.index = 0

    @property
    def current(self) -> str:
        return self.tokens[self.index] if self.index < len(self.tokens) else ""

    def advance(self) -> str:
        token = self.current
        self.index += 1
        return token

    def parse(self) -> Poly:
        if not self.tokens:
            raise AlgebraError("an expression is missing")
        result = self.sum()
        if self.current:
            raise AlgebraError(f"unexpected '{self.current}'")
        return result

    def sum(self) -> Poly:
        total = self.product()
        while self.current in ("+", "-"):
            if self.advance() == "+":
                total += self.product()
            else:
                total -= self.product()
        return total

    def product(self) -> Poly:
        result = self.signed()
        while self.current:
            if self.current == "*":
                self.advance()
                result *= self.signed()
            elif self.current == "/":
                self.advance()
                divisor = self.signed()
                if divisor.degree > 0:
                    raise AlgebraError("can only divide by a constant here; use 'divide'")
                result = divmod(result, divisor)[0]
            elif self.current == "(" or self.current[0].isalnum():
                result *= self.power()
            else:
                break
        return result

    def signed(self) -> Poly:
        if self.current == "-":
            self.advance()
            return -self.signed()
        return self.power()

    def power(self) -> Poly:
        base = self.atom()
        if self.current != "^":
            return base
        self.advance()
        exponent = self.advance()
        if not exponent.isdigit():
            raise AlgebraError("an exponent must be a whole number")
        return base ** int(exponent)

    def atom(self) -> Poly:
        token = self.advance()
        if not token:
            raise AlgebraError("the expression ends too early")
        if token.isdigit():
            return Poly([int(token)])
        if token == "(":
            inner = self.sum()
            if self.advance() != ")":
                raise AlgebraError("missing ')'")
            return inner
        if token == "x":
            return X
        if token in self.names:
            return self.names[token]
        if token[0].isalpha():
            raise AlgebraError(f"'{token}' is not defined")
        raise AlgebraError(f"unexpected '{token}'")


class Session:
    def __init__(self):
        self.names: dict[str, Poly] = {}

    def poly(self, text: str) -> Poly:
        return Parser(text, self.names).parse()

    def constant(self, text: str) -> Fraction:
        value = self.poly(text)
        if value.degree > 0:
            raise AlgebraError(f"'{text.strip()}' is not a constant")
        return value.lead

    def split(self, text: str, *words: str) -> list[str]:
        """Split 'A by B' style arguments at the given words, in order."""
        parts = []
        for word in words:
            before, found, text = text.partition(f" {word} ")
            if not found:
                raise AlgebraError(f"expected '{word}'")
            parts.append(before)
        return [*parts, text]

    def execute(self, line: str) -> str:
        if definition := re.fullmatch(r"(\w+)\s*=(.*)", line):
            return self.define(*definition.groups())
        verb, _, rest = line.partition(" ")
        if verb == "show":
            return str(self.poly(rest))
        if verb == "divide":
            top, bottom = map(self.poly, self.split(rest, "by"))
            quotient, remainder = divmod(top, bottom)
            return f"quotient {quotient}, remainder {remainder}"
        if verb == "gcd":
            return str(poly_gcd(*map(self.poly, self.split(rest, "and"))))
        if verb == "diff":
            return str(self.poly(rest).derivative())
        if verb == "integral":
            body, low, high = self.split(rest, "from", "to")
            area = self.poly(body).antiderivative()
            return str(area(self.constant(high)) - area(self.constant(low)))
        if verb == "value":
            body, point = self.split(rest, "at")
            return str(self.poly(body)(self.constant(point)))
        if verb == "factor":
            return factor(self.poly(rest))
        if verb == "names":
            listing = [f"{name} = {p}" for name, p in sorted(self.names.items())]
            return "\n  ".join(listing) or "nothing defined"
        raise AlgebraError(f"unknown statement '{verb}'")

    def define(self, name: str, body: str) -> str:
        if name == "x" or not name[0].isalpha():
            raise AlgebraError(f"'{name}' cannot be used as a name")
        self.names[name] = self.poly(body)
        return f"{name} = {self.names[name]}"


def main():
    session = Session()
    for raw in sys.stdin:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        print(f"> {line}")
        try:
            print(f"  {session.execute(line)}")
        except ValueError as error:  # also raised for numbers too long to print
            print(f"  error: {error}")


if __name__ == "__main__":
    main()
