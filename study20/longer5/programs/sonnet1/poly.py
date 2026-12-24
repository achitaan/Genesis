"""A calculator for polynomials in x, y and z modulo the prime 10007."""

import re
import sys
from dataclasses import dataclass

PRIME = 10007
MAX_DEGREE = 20
VARIABLES = "xyz"

# A polynomial maps exponent triples to coefficients in 1 .. PRIME - 1.
Monomial = tuple[int, int, int]
Poly = dict[Monomial, int]
# An expression is a nested tuple: ("num", 3), ("+", left, right), and so on.
Expr = tuple

TOKEN = re.compile(r" *(?:([0-9]+)|([xyz])|([A-Z])|([-+*^()=;]))")


class CommandError(Exception):
    pass


@dataclass(frozen=True)
class Token:
    kind: str  # "num", "var", "name", "end", or the operator itself
    text: str = ""


def tokenize(source: str) -> list[Token]:
    source = source.rstrip(" ")
    tokens = []
    position = 0
    while position < len(source):
        match = TOKEN.match(source, position)
        if not match:
            raise CommandError("syntax")
        number, variable, name, operator = match.groups()
        if number:
            if len(number) > 9:
                raise CommandError("syntax")
            tokens.append(Token("num", number))
        elif variable:
            tokens.append(Token("var", variable))
        elif name:
            tokens.append(Token("name", name))
        else:
            tokens.append(Token(operator, operator))
        position = match.end()
    return [*tokens, Token("end")]


class Parser:
    def __init__(self, source: str) -> None:
        self.tokens = tokenize(source)
        self.position = 0
        self.names: list[str] = []  # names used in expressions, left to right

    def accept(self, kind: str) -> str | None:
        token = self.tokens[self.position]
        if token.kind != kind:
            return None
        self.position += 1
        return token.text

    def expect(self, kind: str) -> str:
        text = self.accept(kind)
        if text is None:
            raise CommandError("syntax")
        return text

    def expression(self) -> Expr:
        node = self.term()
        while operator := self.accept("+") or self.accept("-"):
            node = (operator, node, self.term())
        return node

    def term(self) -> Expr:
        node = self.factor()
        while self.accept("*"):
            node = ("*", node, self.factor())
        return node

    def factor(self) -> Expr:
        if self.accept("-"):
            return ("neg", self.factor())
        node = self.atom()
        if self.accept("^"):
            node = ("^", node, int(self.expect("num")))
        return node

    def atom(self) -> Expr:
        if (number := self.accept("num")) is not None:
            return ("num", int(number))
        if variable := self.accept("var"):
            return ("var", variable)
        if name := self.accept("name"):
            self.names.append(name)
            return ("name", name)
        self.expect("(")
        node = self.expression()
        self.expect(")")
        return node


def degree(poly: Poly) -> int:
    return max(map(sum, poly), default=0)


def collect(terms) -> Poly:
    """Sum (monomial, coefficient) pairs, dropping zeros."""
    result: Poly = {}
    for monomial, coefficient in terms:
        result[monomial] = (result.get(monomial, 0) + coefficient) % PRIME
    return {m: c for m, c in result.items() if c}


def constant(value: int) -> Poly:
    return collect([((0, 0, 0), value)])


def variable(name: str) -> Poly:
    return {tuple(int(v == name) for v in VARIABLES): 1}


def add(a: Poly, b: Poly, sign: int = 1) -> Poly:
    return collect([*a.items(), *((m, sign * c) for m, c in b.items())])


def multiply(a: Poly, b: Poly) -> Poly:
    if a and b and degree(a) + degree(b) > MAX_DEGREE:
        raise CommandError("too large")
    return collect(
        ((i + l, j + m, k + n), c * d)
        for (i, j, k), c in a.items()
        for (l, m, n), d in b.items()
    )


def power(base: Poly, exponent: int) -> Poly:
    if exponent == 0:
        return constant(1)
    if degree(base) == 0:
        return constant(pow(base.get((0, 0, 0), 0), exponent, PRIME))
    if degree(base) * exponent > MAX_DEGREE:
        raise CommandError("too large")
    result = constant(1)
    for _ in range(exponent):
        result = multiply(result, base)
    return result


def evaluate(node: Expr, store: dict[str, Poly]) -> Poly:
    match node:
        case ("num", value):
            return constant(value)
        case ("var", name):
            return variable(name)
        case ("name", name):
            return store[name]
        case ("neg", operand):
            return add({}, evaluate(operand, store), -1)
        case ("^", base, exponent):
            return power(evaluate(base, store), exponent)
        case (operator, left, right):
            a, b = evaluate(left, store), evaluate(right, store)
            if operator == "*":
                return multiply(a, b)
            return add(a, b, 1 if operator == "+" else -1)
    raise AssertionError(node)


def order(monomial: Monomial) -> tuple[int, int, int]:
    """Graded lexicographic sort key: larger keys print first."""
    return sum(monomial), monomial[0], monomial[1]


def show(poly: Poly) -> str:
    text = ""
    for monomial in sorted(poly, key=order, reverse=True):
        coefficient = poly[monomial]
        if coefficient > PRIME // 2:
            coefficient -= PRIME
        factors = [v if e == 1 else f"{v}^{e}"
                   for v, e in zip(VARIABLES, monomial) if e]
        if abs(coefficient) != 1 or not factors:
            factors.insert(0, str(abs(coefficient)))
        term = "*".join(factors)
        if text:
            text += f" {'-' if coefficient < 0 else '+'} {term}"
        else:
            text = f"-{term}" if coefficient < 0 else term
    return text or "0"


def differentiate(poly: Poly, name: str) -> Poly:
    index = VARIABLES.index(name)
    return collect(
        (m[:index] + (m[index] - 1,) + m[index + 1:], c * m[index])
        for m, c in poly.items() if m[index]
    )


def substitute(poly: Poly, name: str, replacement: Poly) -> Poly:
    index = VARIABLES.index(name)
    # Every single term must fit, even if the terms would later cancel.
    for monomial in poly:
        exponent = monomial[index]
        vanishes = exponent and not replacement
        total = sum(monomial) + exponent * (degree(replacement) - 1)
        if not vanishes and total > MAX_DEGREE:
            raise CommandError("too large")
    result: Poly = {}
    for monomial, coefficient in poly.items():
        exponent = monomial[index]
        if exponent and not replacement:
            continue
        rest = monomial[:index] + (0,) + monomial[index + 1:]
        term = multiply({rest: coefficient}, power(replacement, exponent))
        result = add(result, term)
    return result


def divide(dividend: Poly, divisor: Poly) -> tuple[Poly, Poly]:
    lead = max(divisor, key=order)
    inverse = pow(divisor[lead], -1, PRIME)
    work = dict(dividend)
    quotient: Poly = {}
    remainder: Poly = {}
    while work:
        top = max(work, key=order)
        shift = tuple(a - b for a, b in zip(top, lead))
        if min(shift) < 0:
            remainder[top] = work.pop(top)
            continue
        factor = work[top] * inverse % PRIME
        quotient[shift] = factor
        work = add(work, multiply({shift: factor}, divisor), -1)
    return quotient, remainder


def require_univariate(name: str, *polys: Poly) -> None:
    index = VARIABLES.index(name)
    for poly in polys:
        if any(e for m in poly for i, e in enumerate(m) if i != index):
            raise CommandError("not univariate")


def gcd(a: Poly, b: Poly) -> Poly:
    while b:
        a, b = b, divide(a, b)[1]
    if not a:
        return a
    inverse = pow(a[max(a, key=order)], -1, PRIME)
    return multiply(a, constant(inverse))


def synthetic_division(coefficients: list[int], root: int) -> tuple[list[int], int]:
    """Divide by (t - root); coefficients run from the highest power down."""
    partial = []
    value = 0
    for coefficient in coefficients:
        value = (value * root + coefficient) % PRIME
        partial.append(value)
    remainder = partial.pop()
    return partial, remainder


def roots(poly: Poly, name: str) -> str:
    if not poly:
        return "all"
    index = VARIABLES.index(name)
    by_exponent = {m[index]: c for m, c in poly.items()}
    coefficients = [by_exponent.get(e, 0) for e in range(max(by_exponent), -1, -1)]
    found = []
    for root in range(PRIME):
        multiplicity = 0
        while len(coefficients) > 1:
            quotient, remainder = synthetic_division(coefficients, root)
            if remainder:
                break
            coefficients = quotient
            multiplicity += 1
        if multiplicity:
            found.append(f"{root}:{multiplicity}")
    return " ".join(found) or "none"


COMMANDS = {"let", "show", "diff", "put", "div", "gcd", "roots", "info",
            "drop", "list"}


def execute(command: str, source: str, store: dict[str, Poly]) -> None:
    if command not in COMMANDS:
        raise CommandError("unknown command")

    # Parse the whole line before looking anything up.
    parser = Parser(source)
    target = var = ""
    expressions: list[Expr] = []
    match command:
        case "let":
            target = parser.expect("name")
            parser.expect("=")
            expressions = [parser.expression()]
        case "show" | "info":
            expressions = [parser.expression()]
        case "diff" | "roots":
            var = parser.expect("var")
            expressions = [parser.expression()]
        case "put" | "gcd" | "div":
            if command != "div":
                var = parser.expect("var")
            expressions = [parser.expression()]
            parser.expect(";")
            expressions.append(parser.expression())
        case "drop":
            target = parser.expect("name")
            parser.names.append(target)
    parser.expect("end")

    for name in parser.names:
        if name not in store:
            raise CommandError(f"unknown name {name}")
    values = [evaluate(e, store) for e in expressions]

    match command, values:
        case "let", [value]:
            store[target] = value
            print(f"{target} = {show(value)}")
        case "show", [value]:
            print(show(value))
        case "diff", [value]:
            print(show(differentiate(value, var)))
        case "put", [value, replacement]:
            print(show(substitute(value, var, replacement)))
        case "div", [dividend, divisor]:
            if not divisor:
                raise CommandError("division by zero")
            quotient, remainder = divide(dividend, divisor)
            print(f"quotient {show(quotient)}")
            print(f"remainder {show(remainder)}")
        case "gcd", [a, b]:
            require_univariate(var, a, b)
            print(show(gcd(a, b)))
        case "roots", [value]:
            require_univariate(var, value)
            print(roots(value, var))
        case "info", [value]:
            present = "".join(
                v for i, v in enumerate(VARIABLES) if any(m[i] for m in value))
            print(f"degree {degree(value)} terms {len(value)} vars {present or '-'}")
        case "drop", []:
            del store[target]
            print(f"dropped {target}")
        case "list", []:
            for name in sorted(store):
                print(f"{name} = {show(store[name])}")
            if not store:
                print("empty")


def main() -> None:
    sys.setrecursionlimit(10_000)  # deeply nested parentheses are legal input
    store: dict[str, Poly] = {}
    for line in sys.stdin:
        line = line.rstrip("\n").lstrip(" ")
        if not line:
            continue
        command, _, source = line.partition(" ")
        try:
            execute(command, source, store)
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
