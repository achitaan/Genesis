"""A calculator for polynomials in x, y and z modulo the prime 10007."""

import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

PRIME = 10007
MAX_DEGREE = 20
VARIABLES = "xyz"

type Monomial = tuple[int, int, int]  # exponents of x, y and z


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


def print_order(monomial: Monomial) -> tuple[int, Monomial]:
    """Sort key under which the first term in printing order is the greatest."""
    return sum(monomial), monomial


class Polynomial:
    """An immutable polynomial, stored as its nonzero coefficients."""

    def __init__(self, terms: Iterable[tuple[Monomial, int]] = ()) -> None:
        """Add up the given terms, which may repeat monomials."""
        totals: dict[Monomial, int] = {}
        for monomial, coefficient in terms:
            totals[monomial] = totals.get(monomial, 0) + coefficient
        self.terms = {m: c % PRIME for m, c in totals.items() if c % PRIME}

    @classmethod
    def constant(cls, value: int) -> "Polynomial":
        return cls([((0, 0, 0), value)])

    @classmethod
    def variable(cls, name: str) -> "Polynomial":
        x, y, z = (int(name == other) for other in VARIABLES)
        return cls([((x, y, z), 1)])

    def __bool__(self) -> bool:
        return bool(self.terms)

    def __add__(self, other: "Polynomial") -> "Polynomial":
        return Polynomial([*self.terms.items(), *other.terms.items()])

    def __neg__(self) -> "Polynomial":
        return Polynomial((m, -c) for m, c in self.terms.items())

    def __sub__(self, other: "Polynomial") -> "Polynomial":
        return self + -other

    def __mul__(self, other: "Polynomial") -> "Polynomial":
        if self.degree + other.degree > MAX_DEGREE and self and other:
            raise CommandError("too large")
        return Polynomial(
            ((x1 + x2, y1 + y2, z1 + z2), c1 * c2)
            for (x1, y1, z1), c1 in self.terms.items()
            for (x2, y2, z2), c2 in other.terms.items()
        )

    def __pow__(self, exponent: int) -> "Polynomial":
        if self.degree == 0:
            value = self.terms.get((0, 0, 0), 0)
            return Polynomial.constant(pow(value, exponent, PRIME))
        if self.degree * exponent > MAX_DEGREE:
            raise CommandError("too large")
        result = Polynomial.constant(1)
        for _ in range(exponent):
            result *= self
        return result

    def __divmod__(self, divisor: "Polynomial") -> tuple["Polynomial", "Polynomial"]:
        """Divide term by term, moving whatever cannot be cancelled to the remainder."""
        lead = divisor.leading_monomial
        inverse = pow(divisor.terms[lead], -1, PRIME)
        rest = dict(self.terms)
        quotient: dict[Monomial, int] = {}
        remainder: dict[Monomial, int] = {}
        while rest:
            first = max(rest, key=print_order)
            x, y, z = (a - b for a, b in zip(first, lead))
            if min(x, y, z) < 0:
                remainder[first] = rest.pop(first)
                continue
            factor = quotient[x, y, z] = rest[first] * inverse % PRIME
            for (dx, dy, dz), coefficient in divisor.terms.items():
                target = (x + dx, y + dy, z + dz)
                value = (rest.get(target, 0) - factor * coefficient) % PRIME
                if value:
                    rest[target] = value
                else:
                    rest.pop(target, None)
        return Polynomial(quotient.items()), Polynomial(remainder.items())

    def __str__(self) -> str:
        if not self:
            return "0"
        pieces: list[str] = []
        for monomial in sorted(self.terms, key=print_order, reverse=True):
            coefficient = self.terms[monomial]
            negative = coefficient > PRIME // 2
            size = PRIME - coefficient if negative else coefficient
            factors = [
                name if exponent == 1 else f"{name}^{exponent}"
                for name, exponent in zip(VARIABLES, monomial)
                if exponent
            ]
            if size != 1 or not factors:
                factors.insert(0, str(size))
            if pieces:
                pieces.append(" - " if negative else " + ")
            elif negative:
                pieces.append("-")
            pieces.append("*".join(factors))
        return "".join(pieces)

    @property
    def degree(self) -> int:
        """The total degree, taken as 0 for the zero polynomial."""
        return max(map(sum, self.terms), default=0)

    @property
    def leading_monomial(self) -> Monomial:
        return max(self.terms, key=print_order)

    @property
    def variables(self) -> str:
        return "".join(
            name
            for index, name in enumerate(VARIABLES)
            if any(monomial[index] for monomial in self.terms)
        )

    def monic(self) -> "Polynomial":
        if not self:
            return self
        inverse = pow(self.terms[self.leading_monomial], -1, PRIME)
        return self * Polynomial.constant(inverse)

    def derivative(self, variable: str) -> "Polynomial":
        index = VARIABLES.index(variable)
        return Polynomial(
            (with_exponent(m, index, m[index] - 1), c * m[index])
            for m, c in self.terms.items()
            if m[index]
        )

    def substitute(self, variable: str, value: "Polynomial") -> "Polynomial":
        index = VARIABLES.index(variable)
        by_exponent: dict[int, list[tuple[Monomial, int]]] = {}
        for monomial, coefficient in self.terms.items():
            rest = with_exponent(monomial, index, 0)
            by_exponent.setdefault(monomial[index], []).append((rest, coefficient))
        result = Polynomial()
        for exponent, terms in by_exponent.items():
            result += Polynomial(terms) * value**exponent
        return result

    def coefficients(self, variable: str) -> list[int]:
        """Coefficients of a polynomial in one variable, highest power first."""
        index = VARIABLES.index(variable)
        result = [0] * (self.degree + 1)
        for monomial, coefficient in self.terms.items():
            result[self.degree - monomial[index]] = coefficient
        return result


def with_exponent(monomial: Monomial, index: int, exponent: int) -> Monomial:
    x, y, z = (exponent if i == index else e for i, e in enumerate(monomial))
    return x, y, z


def gcd(a: Polynomial, b: Polynomial) -> Polynomial:
    while b:
        a, b = b, divmod(a, b)[1]
    return a.monic()


def divide_by_root(coefficients: list[int], root: int) -> tuple[list[int], int]:
    """Divide by (variable - root), giving the quotient and the value at the root."""
    quotient: list[int] = []
    value = 0
    for coefficient in coefficients:
        value = (value * root + coefficient) % PRIME
        quotient.append(value)
    return quotient[:-1], value


def find_roots(coefficients: list[int]) -> list[tuple[int, int]]:
    """Return the (root, multiplicity) pairs of a nonzero polynomial."""
    roots: list[tuple[int, int]] = []
    for root in range(PRIME):
        if len(coefficients) == 1:
            break
        multiplicity = 0
        quotient, value = divide_by_root(coefficients, root)
        while value == 0:
            multiplicity += 1
            coefficients = quotient
            quotient, value = divide_by_root(coefficients, root)
        if multiplicity:
            roots.append((root, multiplicity))
    return roots


# Expression trees


@dataclass(frozen=True)
class Number:
    value: int


@dataclass(frozen=True)
class Variable:
    name: str


@dataclass(frozen=True)
class Name:
    name: str


@dataclass(frozen=True)
class Negate:
    operand: "Expression"


@dataclass(frozen=True)
class Power:
    base: "Expression"
    exponent: int


@dataclass(frozen=True)
class Binary:
    operator: str
    left: "Expression"
    right: "Expression"


type Expression = Number | Variable | Name | Negate | Power | Binary


class Parser:
    """Recursive-descent parser for whatever follows the command word."""

    def __init__(self, text: str) -> None:
        self.tokens = re.findall(r"[0-9]+|[^ ]", text)
        self.position = 0

    def _accept(self, pattern: str) -> str | None:
        """Consume and return the next token if it matches the pattern."""
        if self.position < len(self.tokens):
            token = self.tokens[self.position]
            if re.fullmatch(pattern, token):
                self.position += 1
                return token
        return None

    def expect(self, pattern: str) -> str:
        token = self._accept(pattern)
        if token is None:
            raise CommandError("syntax")
        return token

    def variable(self) -> str:
        return self.expect("[xyz]")

    def name(self) -> str:
        return self.expect("[A-Z]")

    def number(self) -> int:
        return int(self.expect("[0-9]{1,9}"))

    def finish(self) -> None:
        if self.position < len(self.tokens):
            raise CommandError("syntax")

    def expression(self) -> Expression:
        return self._left_grouping("[+-]", self._product)

    def _product(self) -> Expression:
        return self._left_grouping("[*]", self._unary)

    def _left_grouping(
        self, operators: str, operand: Callable[[], Expression]
    ) -> Expression:
        left = operand()
        while operator := self._accept(operators):
            left = Binary(operator, left, operand())
        return left

    def _unary(self) -> Expression:
        if self._accept("-"):
            return Negate(self._unary())
        return self._power()

    def _power(self) -> Expression:
        base = self._atom()
        return Power(base, self.number()) if self._accept(r"\^") else base

    def _atom(self) -> Expression:
        if self._accept(r"\("):
            inner = self.expression()
            self.expect(r"\)")
            return inner
        if variable := self._accept("[xyz]"):
            return Variable(variable)
        if name := self._accept("[A-Z]"):
            return Name(name)
        return Number(self.number())


# Commands. Each has a parser, which reads all its arguments, and an action.


@dataclass
class Arguments:
    """The parsed arguments of a command; each command uses what it needs."""

    target: str = ""
    variable: str = ""
    expressions: list[Expression] = field(default_factory=list)


def parse_nothing(parser: Parser) -> Arguments:
    return Arguments()


def parse_let(parser: Parser) -> Arguments:
    target = parser.name()
    parser.expect("=")
    return Arguments(target=target, expressions=[parser.expression()])


def parse_drop(parser: Parser) -> Arguments:
    return Arguments(target=parser.name())


def parse_one(parser: Parser) -> Arguments:
    return Arguments(expressions=[parser.expression()])


def parse_two(parser: Parser) -> Arguments:
    first = parser.expression()
    parser.expect(";")
    return Arguments(expressions=[first, parser.expression()])


def with_variable(parse: Callable[[Parser], Arguments]) -> Callable[[Parser], Arguments]:
    """Make a parser that reads a variable before the other arguments."""

    def parse_with_variable(parser: Parser) -> Arguments:
        variable = parser.variable()
        arguments = parse(parser)
        arguments.variable = variable
        return arguments

    return parse_with_variable


def require_univariate(variable: str, *values: Polynomial) -> None:
    if any(value.variables not in ("", variable) for value in values):
        raise CommandError("not univariate")


class Calculator:
    def __init__(self) -> None:
        self.stored: dict[str, Polynomial] = {}

    def execute(self, line: str) -> str:
        command, _, rest = line.partition(" ")
        if command not in COMMANDS:
            raise CommandError("unknown command")
        parse, action = COMMANDS[command]
        parser = Parser(rest)
        arguments = parse(parser)
        parser.finish()
        self._check_names(parser.tokens[1:] if command == "let" else parser.tokens)
        values = [self._evaluate(e) for e in arguments.expressions]
        return action(self, arguments, *values)

    def _check_names(self, tokens: list[str]) -> None:
        for token in tokens:
            if re.fullmatch("[A-Z]", token) and token not in self.stored:
                raise CommandError(f"unknown name {token}")

    def _evaluate(self, expression: Expression) -> Polynomial:
        match expression:
            case Number(value):
                return Polynomial.constant(value)
            case Variable(name):
                return Polynomial.variable(name)
            case Name(name):
                return self.stored[name]
            case Negate(operand):
                return -self._evaluate(operand)
            case Power(base, exponent):
                return self._evaluate(base) ** exponent
            case Binary(operator, left, right):
                a, b = self._evaluate(left), self._evaluate(right)
                match operator:
                    case "+":
                        return a + b
                    case "-":
                        return a - b
                    case _:
                        return a * b

    def let(self, arguments: Arguments, value: Polynomial) -> str:
        self.stored[arguments.target] = value
        return f"{arguments.target} = {value}"

    def show(self, arguments: Arguments, value: Polynomial) -> str:
        return str(value)

    def diff(self, arguments: Arguments, value: Polynomial) -> str:
        return str(value.derivative(arguments.variable))

    def put(self, arguments: Arguments, value: Polynomial, new: Polynomial) -> str:
        return str(value.substitute(arguments.variable, new))

    def div(self, arguments: Arguments, value: Polynomial, by: Polynomial) -> str:
        if not by:
            raise CommandError("division by zero")
        quotient, remainder = divmod(value, by)
        return f"quotient {quotient}\nremainder {remainder}"

    def gcd(self, arguments: Arguments, a: Polynomial, b: Polynomial) -> str:
        require_univariate(arguments.variable, a, b)
        return str(gcd(a, b))

    def roots(self, arguments: Arguments, value: Polynomial) -> str:
        require_univariate(arguments.variable, value)
        if not value:
            return "all"
        roots = find_roots(value.coefficients(arguments.variable))
        return " ".join(f"{root}:{count}" for root, count in roots) or "none"

    def info(self, arguments: Arguments, value: Polynomial) -> str:
        variables = value.variables or "-"
        return f"degree {value.degree} terms {len(value.terms)} vars {variables}"

    def drop(self, arguments: Arguments) -> str:
        del self.stored[arguments.target]
        return f"dropped {arguments.target}"

    def list(self, arguments: Arguments) -> str:
        lines = [f"{name} = {value}" for name, value in sorted(self.stored.items())]
        return "\n".join(lines) or "empty"


COMMANDS = {
    "let": (parse_let, Calculator.let),
    "show": (parse_one, Calculator.show),
    "diff": (with_variable(parse_one), Calculator.diff),
    "put": (with_variable(parse_two), Calculator.put),
    "div": (parse_two, Calculator.div),
    "gcd": (with_variable(parse_two), Calculator.gcd),
    "roots": (with_variable(parse_one), Calculator.roots),
    "info": (parse_one, Calculator.info),
    "drop": (parse_drop, Calculator.drop),
    "list": (parse_nothing, Calculator.list),
}


def main() -> None:
    # A line of 200 opening brackets nests several calls deep per bracket.
    sys.setrecursionlimit(5000)
    calculator = Calculator()
    for raw_line in sys.stdin:
        line = raw_line.strip(" \n")
        if not line:
            continue
        try:
            print(calculator.execute(line))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
