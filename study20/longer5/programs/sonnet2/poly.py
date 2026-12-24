"""A calculator for polynomials in x, y, z with coefficients modulo 10007."""

import re
import sys

PRIME = 10007
MAX_DEGREE = 20
VARS = "xyz"
CONSTANT = (0, 0, 0)


class CommandError(Exception):
    pass


def order_key(monomial: tuple[int, int, int]) -> tuple[int, int, int]:
    """Larger keys print first: total degree, then exponent of x, then of y."""
    return sum(monomial), monomial[0], monomial[1]


class Poly:
    """An immutable polynomial: monomial exponents mapped to nonzero residues."""

    def __init__(self, terms: dict[tuple[int, int, int], int] | None = None) -> None:
        self.terms = {m: c % PRIME for m, c in (terms or {}).items() if c % PRIME}

    @classmethod
    def constant(cls, value: int) -> "Poly":
        return cls({CONSTANT: value})

    @classmethod
    def variable(cls, index: int) -> "Poly":
        return cls({tuple(int(i == index) for i in range(3)): 1})

    def __bool__(self) -> bool:
        return bool(self.terms)

    @property
    def degree(self) -> int:
        return max(map(sum, self.terms), default=0)

    def variables(self) -> set[int]:
        return {i for m in self.terms for i in range(3) if m[i]}

    def leading(self) -> tuple[tuple[int, int, int], int]:
        monomial = max(self.terms, key=order_key)
        return monomial, self.terms[monomial]

    def __add__(self, other: "Poly") -> "Poly":
        result = dict(self.terms)
        for m, c in other.terms.items():
            result[m] = result.get(m, 0) + c
        return Poly(result)

    def __neg__(self) -> "Poly":
        return Poly({m: -c for m, c in self.terms.items()})

    def __sub__(self, other: "Poly") -> "Poly":
        return self + -other

    def __mul__(self, other: "Poly") -> "Poly":
        if self and other and self.degree + other.degree > MAX_DEGREE:
            raise CommandError("too large")
        result: dict[tuple[int, int, int], int] = {}
        for (a, b, c), u in self.terms.items():
            for (d, e, f), v in other.terms.items():
                key = a + d, b + e, c + f
                result[key] = result.get(key, 0) + u * v
        return Poly(result)

    def __pow__(self, exponent: int) -> "Poly":
        if self.degree == 0:
            return Poly.constant(pow(self.terms.get(CONSTANT, 0), exponent, PRIME))
        if self.degree * exponent > MAX_DEGREE:
            raise CommandError("too large")
        result = Poly.constant(1)
        for _ in range(exponent):
            result *= self
        return result

    def derivative(self, index: int) -> "Poly":
        result = {}
        for m, c in self.terms.items():
            if m[index]:
                lowered = list(m)
                lowered[index] -= 1
                result[tuple(lowered)] = c * m[index]
        return Poly(result)

    def substitute(self, index: int, value: "Poly") -> "Poly":
        for m in self.terms:
            exponent = m[index]
            if (value or not exponent) and sum(m) - exponent + exponent * value.degree > MAX_DEGREE:
                raise CommandError("too large")
        powers = [Poly.constant(1)]
        for _ in range(max((m[index] for m in self.terms), default=0)):
            powers.append(powers[-1] * value)
        result = Poly()
        for m, c in self.terms.items():
            rest = list(m)
            rest[index] = 0
            result += Poly({tuple(rest): c}) * powers[m[index]]
        return result

    def __divmod__(self, divisor: "Poly") -> tuple["Poly", "Poly"]:
        lead, lead_coefficient = divisor.leading()
        inverse = pow(lead_coefficient, -1, PRIME)
        rest = dict(self.terms)
        quotient, remainder = {}, {}
        while rest:
            monomial = max(rest, key=order_key)
            coefficient = rest[monomial]
            shift = tuple(a - b for a, b in zip(monomial, lead))
            if min(shift) < 0:
                remainder[monomial] = rest.pop(monomial)
                continue
            factor = coefficient * inverse % PRIME
            quotient[shift] = factor
            for m, c in divisor.terms.items():
                key = tuple(a + b for a, b in zip(m, shift))
                updated = (rest.get(key, 0) - factor * c) % PRIME
                if updated:
                    rest[key] = updated
                else:
                    rest.pop(key, None)
        return Poly(quotient), Poly(remainder)

    def monic(self) -> "Poly":
        if not self:
            return self
        return self * Poly.constant(pow(self.leading()[1], -1, PRIME))

    def __str__(self) -> str:
        text = ""
        for monomial in sorted(self.terms, key=order_key, reverse=True):
            coefficient = self.terms[monomial]
            if coefficient > PRIME // 2:
                coefficient -= PRIME
            factors = [v if e == 1 else f"{v}^{e}" for v, e in zip(VARS, monomial) if e]
            if abs(coefficient) != 1 or not factors:
                factors.insert(0, str(abs(coefficient)))
            term = "*".join(factors)
            if not text:
                text = f"-{term}" if coefficient < 0 else term
            else:
                text += f" - {term}" if coefficient < 0 else f" + {term}"
        return text or "0"


# Parsing. Expressions become nested tuples so that syntax is checked in full
# before names are looked up or anything is evaluated.

class Tokens:
    def __init__(self, text: str) -> None:
        self.tokens = re.findall(r"[0-9]+|[^ ]", text)
        self.position = 0

    def peek(self) -> str:
        return self.tokens[self.position] if self.position < len(self.tokens) else ""

    def take(self) -> str:
        token = self.peek()
        self.position += 1
        return token

    def accept(self, token: str) -> bool:
        if self.peek() != token:
            return False
        self.position += 1
        return True

    def expect(self, token: str) -> None:
        if not self.accept(token):
            raise CommandError("syntax")

    def number(self) -> int:
        token = self.take()
        if not re.fullmatch(r"[0-9]{1,9}", token):
            raise CommandError("syntax")
        return int(token)

    def variable(self) -> int:
        token = self.take()
        if token not in ("x", "y", "z"):
            raise CommandError("syntax")
        return VARS.index(token)

    def name(self) -> str:
        token = self.take()
        if not re.fullmatch(r"[A-Z]", token):
            raise CommandError("syntax")
        return token

    def expression(self):
        node = self.product()
        while self.peek() in ("+", "-"):
            node = (self.take(), node, self.product())
        return node

    def product(self):
        node = self.unary()
        while self.accept("*"):
            node = ("*", node, self.unary())
        return node

    def unary(self):
        negations = 0
        while self.accept("-"):
            negations += 1
        node = self.atom()
        if self.accept("^"):
            node = ("^", node, self.number())
        for _ in range(negations):
            node = ("neg", node)
        return node

    def atom(self):
        token = self.peek()
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if token[:1].isdigit():
            return ("num", self.number())
        if token in ("x", "y", "z"):
            return ("var", self.variable())
        return ("name", self.name())


def names_in(node):
    """Names used in an expression tree, left to right."""
    match node:
        case ("name", name):
            yield name
        case ("num" | "var", _):
            pass
        case ("^" | "neg", operand, *_):
            yield from names_in(operand)
        case (_, left, right):
            yield from names_in(left)
            yield from names_in(right)


def evaluate(node, stored: dict[str, Poly]) -> Poly:
    match node:
        case ("num", value):
            return Poly.constant(value)
        case ("var", index):
            return Poly.variable(index)
        case ("name", name):
            return stored[name]
        case ("neg", operand):
            return -evaluate(operand, stored)
        case ("^", base, exponent):
            return evaluate(base, stored) ** exponent
        case (operator, left, right):
            a, b = evaluate(left, stored), evaluate(right, stored)
            match operator:
                case "+":
                    return a + b
                case "-":
                    return a - b
                case "*":
                    return a * b


def coefficients(poly: Poly, index: int) -> list[int]:
    """Coefficients of a nonzero univariate polynomial, highest degree first."""
    values = [0] * (poly.degree + 1)
    for m, c in poly.terms.items():
        values[poly.degree - m[index]] = c
    return values


def find_roots(poly: Poly, index: int) -> list[tuple[int, int]]:
    remaining = coefficients(poly, index)
    roots = []
    for r in range(PRIME):
        multiplicity = 0
        while len(remaining) > 1:
            # Synthetic division by (var - r); the last entry is the remainder.
            row, accumulator = [], 0
            for c in remaining:
                accumulator = (accumulator * r + c) % PRIME
                row.append(accumulator)
            if row.pop():
                break
            remaining = row
            multiplicity += 1
        if multiplicity:
            roots.append((r, multiplicity))
    return roots


def require_univariate(index: int, *polys: Poly) -> None:
    if any(p.variables() - {index} for p in polys):
        raise CommandError("not univariate")


def parse(command: str, tokens: Tokens) -> tuple[str | int | None, list]:
    """Return the command's target (a name or variable) and its expressions."""
    target, expressions = None, []
    match command:
        case "let":
            target = tokens.name()
            tokens.expect("=")
            expressions = [tokens.expression()]
        case "show" | "info":
            expressions = [tokens.expression()]
        case "diff" | "roots":
            target = tokens.variable()
            expressions = [tokens.expression()]
        case "put" | "gcd" | "div":
            if command != "div":
                target = tokens.variable()
            expressions = [tokens.expression()]
            tokens.expect(";")
            expressions.append(tokens.expression())
        case "drop":
            target = tokens.name()
        case "list":
            pass
        case _:
            raise CommandError("unknown command")
    if tokens.peek():
        raise CommandError("syntax")
    return target, expressions


def execute(command: str, rest: str, stored: dict[str, Poly]) -> None:
    target, expressions = parse(command, Tokens(rest))
    used = [name for node in expressions for name in names_in(node)]
    if command == "drop":
        used = [target]
    for name in used:
        if name not in stored:
            raise CommandError(f"unknown name {name}")
    values = [evaluate(node, stored) for node in expressions]

    match command, values:
        case "let", [value]:
            stored[target] = value
            print(f"{target} = {value}")
        case "show", [value]:
            print(value)
        case "diff", [value]:
            print(value.derivative(target))
        case "put", [value, replacement]:
            print(value.substitute(target, replacement))
        case "div", [dividend, divisor]:
            if not divisor:
                raise CommandError("division by zero")
            quotient, remainder = divmod(dividend, divisor)
            print(f"quotient {quotient}")
            print(f"remainder {remainder}")
        case "gcd", [a, b]:
            require_univariate(target, a, b)
            while b:
                a, b = b, divmod(a, b)[1]
            print(a.monic())
        case "roots", [value]:
            require_univariate(target, value)
            if not value:
                print("all")
            else:
                found = find_roots(value, target)
                print(" ".join(f"{r}:{m}" for r, m in found) or "none")
        case "info", [value]:
            present = "".join(VARS[i] for i in sorted(value.variables())) or "-"
            print(f"degree {value.degree} terms {len(value.terms)} vars {present}")
        case "drop", _:
            del stored[target]
            print(f"dropped {target}")
        case "list", _:
            for name in sorted(stored):
                print(f"{name} = {stored[name]}")
            if not stored:
                print("empty")


def main() -> None:
    stored: dict[str, Poly] = {}
    for line in sys.stdin:
        line = line.rstrip("\r\n").lstrip(" ")
        if not line:
            continue
        command, _, rest = line.partition(" ")
        try:
            execute(command, rest, stored)
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
