"""Calculator with user-defined units, driven by one command per input line."""

import re
import sys
from dataclasses import dataclass, field
from fractions import Fraction

RESERVED = {"per", "to", "into", "min", "max", "abs"}
TOKEN = re.compile(r" *(?:(?P<number>[0-9]+(?:\.[0-9]+)?)|(?P<name>[A-Za-z_]+)|(?P<symbol>[-+*/^(),=]))")
MAX_NUMBER_DIGITS = 12
MAX_NAME_LENGTH = 12
MAX_EXPONENT = 20
OVERFLOW_LIMIT = 10**60


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


# ---------------------------------------------------------------- expressions


@dataclass(frozen=True)
class Number:
    text: str


@dataclass(frozen=True)
class Name:
    text: str


@dataclass(frozen=True)
class Power:
    base: "Node"
    exponent: str  # as written, without spaces


@dataclass(frozen=True)
class Operation:
    """Any other operator or function; juxtaposition is `.`, negation `neg`."""

    operator: str
    operands: tuple["Node", ...]


Node = Number | Name | Power | Operation


def format_tree(node: Node) -> str:
    match node:
        case Number(text) | Name(text):
            return text
        case Power(base, exponent):
            return f"(^ {format_tree(base)} {exponent})"
        case Operation(operator, operands):
            return f"({operator} {' '.join(map(format_tree, operands))})"


@dataclass(frozen=True)
class Token:
    kind: str  # "number", "name", or the symbol or reserved word itself
    text: str


def tokenize(text: str) -> list[Token]:
    text = text.rstrip(" ")
    tokens = []
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if match is None:
            raise CommandError("syntax")
        position = match.end()
        kind = match.lastgroup
        word = match[kind]
        if kind == "number" and len(word.replace(".", "")) > MAX_NUMBER_DIGITS:
            raise CommandError("syntax")
        if kind == "name" and len(word) > MAX_NAME_LENGTH:
            raise CommandError("syntax")
        if kind == "symbol" or word in RESERVED:
            kind = word
        tokens.append(Token(kind, word))
    return tokens


class Parser:
    """Recursive-descent parser over the tokens that follow a command word."""

    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.position = 0

    def peek(self) -> str | None:
        """The kind of the next token, or None at the end of the line."""
        if self.position < len(self.tokens):
            return self.tokens[self.position].kind
        return None

    def take(self) -> str:
        token = self.tokens[self.position]
        self.position += 1
        return token.text

    def expect(self, kind: str) -> str:
        if self.peek() != kind:
            raise CommandError("syntax")
        return self.take()

    def expect_end(self) -> None:
        if self.peek() is not None:
            raise CommandError("syntax")

    def expression(self) -> Node:
        node = self.term()
        while self.peek() in ("+", "-"):
            operator = self.take()
            node = Operation(operator, (node, self.term()))
        return node

    def term(self) -> Node:
        node = self.unary()
        while self.peek() in ("*", "/", "per"):
            operator = "*" if self.take() == "*" else "/"
            node = Operation(operator, (node, self.unary()))
        return node

    def unary(self) -> Node:
        if self.peek() == "-":
            self.take()
            return Operation("neg", (self.unary(),))
        return self.juxtaposition()

    def juxtaposition(self) -> Node:
        node = self.power()
        while self.peek() in ("name", "("):
            node = Operation(".", (node, self.power()))
        return node

    def power(self) -> Node:
        base = self.atom()
        if self.peek() != "^":
            return base
        self.take()
        sign = self.take() if self.peek() == "-" else ""
        digits = self.expect("number")
        if "." in digits or int(digits) > MAX_EXPONENT:
            raise CommandError("syntax")
        return Power(base, sign + digits)

    def atom(self) -> Node:
        match self.peek():
            case "number":
                return Number(self.take())
            case "name":
                return Name(self.take())
            case "(":
                self.take()
                node = self.expression()
                self.expect(")")
                return node
            case "abs" | "min" | "max":
                return self.call()
            case _:
                raise CommandError("syntax")

    def call(self) -> Node:
        function = self.take()
        self.expect("(")
        arguments = [self.expression()]
        if function != "abs":
            self.expect(",")
            arguments.append(self.expression())
            while self.peek() == ",":
                self.take()
                arguments.append(self.expression())
        self.expect(")")
        return Operation(function, tuple(arguments))


# --------------------------------------------------------------------- values


@dataclass(frozen=True)
class Quantity:
    number: Fraction
    dimension: dict[str, int] = field(default_factory=dict)  # no zero powers

    def __str__(self) -> str:
        parts = [format_number(self.number)]
        for base, power in sorted(self.dimension.items()):
            parts.append(base if power == 1 else f"{base}^{power}")
        return " ".join(parts)


def format_number(number: Fraction) -> str:
    """Round to 6 decimals, halves away from zero, without trailing zeros."""
    scale = 10**6
    millionths = (2 * abs(number.numerator) * scale + number.denominator) // (2 * number.denominator)
    whole, decimals = divmod(millionths, scale)
    text = f"{whole}.{decimals:06}".rstrip("0").rstrip(".")
    return f"-{text}" if number < 0 and millionths else text


def combine_dimensions(left: dict[str, int], right: dict[str, int], sign: int) -> dict[str, int]:
    """Add (sign 1) or subtract (sign -1) the powers of two dimensions."""
    powers = dict(left)
    for base, power in right.items():
        powers[base] = powers.get(base, 0) + sign * power
    return {base: power for base, power in powers.items() if power}


def multiply(left: Quantity, right: Quantity) -> Quantity:
    return Quantity(left.number * right.number, combine_dimensions(left.dimension, right.dimension, 1))


def divide(left: Quantity, right: Quantity) -> Quantity:
    if right.number == 0:
        raise CommandError("division by zero")
    return Quantity(left.number / right.number, combine_dimensions(left.dimension, right.dimension, -1))


def raise_to_power(base: Quantity, exponent: int) -> Quantity:
    if base.number == 0 and exponent < 0:
        raise CommandError("division by zero")
    dimension = {name: power * exponent for name, power in base.dimension.items() if exponent}
    return Quantity(base.number**exponent, dimension)


def require_same_dimension(quantities: list[Quantity]) -> None:
    if any(quantity.dimension != quantities[0].dimension for quantity in quantities):
        raise CommandError("dimension mismatch")


def apply_operator(operator: str, operands: list[Quantity]) -> Quantity:
    first = operands[0]
    if operator in ("+", "-", "min", "max"):
        require_same_dimension(operands)
    match operator:
        case "+":
            return Quantity(first.number + operands[1].number, first.dimension)
        case "-":
            return Quantity(first.number - operands[1].number, first.dimension)
        case "*" | ".":
            return multiply(first, operands[1])
        case "/":
            return divide(first, operands[1])
        case "neg":
            return Quantity(-first.number, first.dimension)
        case "abs":
            return Quantity(abs(first.number), first.dimension)
        case "min":
            return Quantity(min(operand.number for operand in operands), first.dimension)
        case "max":
            return Quantity(max(operand.number for operand in operands), first.dimension)
        case _:
            raise ValueError(f"unexpected operator {operator}")


def check_overflow(quantity: Quantity) -> Quantity:
    number = quantity.number
    if abs(number.numerator) >= OVERFLOW_LIMIT or number.denominator >= OVERFLOW_LIMIT:
        raise CommandError("overflow")
    return quantity


# ----------------------------------------------------------------- calculator


@dataclass(frozen=True)
class Definition:
    sort: str  # "base", "unit", "prefix" or "let"
    name: str
    value: Quantity
    mentions: frozenset[str] = frozenset()

    @property
    def is_unit(self) -> bool:
        return self.sort in ("base", "unit")

    def __str__(self) -> str:
        if self.sort == "base":
            return f"base {self.name}"
        return f"{self.sort} {self.name} = {self.value}"


class Calculator:
    def __init__(self):
        self.definitions: dict[str, Definition] = {}
        self.commands = {
            "base": self.define_base,
            "unit": lambda parser: self.define("unit", parser),
            "prefix": lambda parser: self.define("prefix", parser),
            "let": lambda parser: self.define("let", parser),
            "drop": self.drop,
            "show": self.show,
            "tree": self.tree,
            "convert": self.convert,
            "split": self.split,
            "list": self.list_definitions,
        }

    def execute(self, line: str) -> str:
        """Run one command and return its output."""
        word, _, rest = line.strip(" ").partition(" ")
        command = self.commands.get(word)
        if command is None:
            raise CommandError("unknown command")
        return command(Parser(tokenize(rest)))

    # Names and evaluation

    def resolve(self, name: str) -> list[Definition]:
        """The definitions NAME stands for: itself, or a prefix and a unit."""
        if name in self.definitions:
            return [self.definitions[name]]
        for length in range(len(name) - 1, 0, -1):
            prefix = self.definitions.get(name[:length])
            unit = self.definitions.get(name[length:])
            if prefix and prefix.sort == "prefix" and unit and unit.is_unit:
                return [prefix, unit]
        raise CommandError(f"unknown {name}")

    def lookup(self, name: str) -> Quantity:
        parts = self.resolve(name)
        if len(parts) == 1:
            return parts[0].value
        prefix, unit = parts
        return multiply(prefix.value, unit.value)

    def evaluate(self, node: Node) -> Quantity:
        match node:
            case Number(text):
                return Quantity(Fraction(text))
            case Name(text):
                return self.lookup(text)
            case Power(base, exponent):
                return check_overflow(raise_to_power(self.evaluate(base), int(exponent)))
            case Operation(operator, operands):
                values = [self.evaluate(operand) for operand in operands]
                return check_overflow(apply_operator(operator, values))

    def mentioned_names(self, node: Node) -> frozenset[str]:
        """Names of all definitions the expression refers to."""
        match node:
            case Number():
                return frozenset()
            case Name(text):
                return frozenset(definition.name for definition in self.resolve(text))
            case Power(base, _):
                return self.mentioned_names(base)
            case Operation(_, operands):
                return frozenset().union(*map(self.mentioned_names, operands))

    # Commands

    def check_not_defined(self, sort: str, name: str) -> None:
        existing = self.definitions.get(name)
        if existing and not (sort == "let" and existing.sort == "let"):
            raise CommandError(f"{name} already defined")

    def define_base(self, parser: Parser) -> str:
        name = parser.expect("name")
        parser.expect_end()
        self.check_not_defined("base", name)
        definition = Definition("base", name, Quantity(Fraction(1), {name: 1}))
        self.definitions[name] = definition
        return str(definition)

    def define(self, sort: str, parser: Parser) -> str:
        name = parser.expect("name")
        parser.expect("=")
        expression = parser.expression()
        parser.expect_end()

        self.check_not_defined(sort, name)
        value = self.evaluate(expression)
        if sort == "prefix" and value.dimension:
            raise CommandError("dimension mismatch")
        if sort != "let" and value.number <= 0:
            raise CommandError("must be positive")
        definition = Definition(sort, name, value, self.mentioned_names(expression))
        self.definitions[name] = definition
        return str(definition)

    def drop(self, parser: Parser) -> str:
        name = parser.expect("name")
        parser.expect_end()
        if name not in self.definitions:
            raise CommandError(f"unknown {name}")
        users = [
            other.name
            for other in self.definitions.values()
            if other.name != name and name in other.mentions
        ]
        if users:
            raise CommandError(f"{name} is used by {min(users)}")
        del self.definitions[name]
        return f"drop {name}"

    def show(self, parser: Parser) -> str:
        expression = parser.expression()
        parser.expect_end()
        return str(self.evaluate(expression))

    def tree(self, parser: Parser) -> str:
        expression = parser.expression()
        parser.expect_end()
        return format_tree(expression)

    def convert(self, parser: Parser) -> str:
        source = parser.expression()
        parser.expect("to")
        target_start = parser.position
        target = parser.expression()
        parser.expect_end()
        target_text = " ".join(token.text for token in parser.tokens[target_start:])

        source_value = self.evaluate(source)
        target_value = self.evaluate(target)
        require_same_dimension([source_value, target_value])
        ratio = divide(source_value, target_value)
        return f"{format_number(ratio.number)} {target_text}"

    def split(self, parser: Parser) -> str:
        expression = parser.expression()
        parser.expect("into")
        names = [parser.expect("name")]
        while parser.peek() is not None:
            names.append(parser.expect("name"))

        value = self.evaluate(expression)
        sizes = [self.unit_size(name, value) for name in names]
        if any(larger <= smaller for larger, smaller in zip(sizes, sizes[1:])):
            raise CommandError("units must decrease")

        remainder = abs(value.number)
        parts = []
        for name, size in zip(names[:-1], sizes):
            count, remainder = divmod(remainder, size)
            parts.append(f"{count} {name}")
        parts.append(f"{format_number(remainder / sizes[-1])} {names[-1]}")
        sign = "-" if value.number < 0 else ""
        return sign + " ".join(parts)

    def unit_size(self, name: str, value: Quantity) -> Fraction:
        """The size of a unit that `value` is to be split into."""
        if not self.resolve(name)[-1].is_unit:
            raise CommandError(f"{name} is not a unit")
        unit = self.lookup(name)
        require_same_dimension([value, unit])
        return unit.number

    def list_definitions(self, parser: Parser) -> str:
        parser.expect_end()
        if not self.definitions:
            return "empty"
        return "\n".join(str(self.definitions[name]) for name in sorted(self.definitions))


def main() -> None:
    # A line of 200 opening parentheses nests deeper than the default allows.
    sys.setrecursionlimit(10_000)
    calculator = Calculator()
    for line in sys.stdin.read().splitlines():
        content = line.strip()
        if not content or content.startswith("#"):
            continue
        try:
            print(calculator.execute(content))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
