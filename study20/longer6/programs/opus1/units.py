"""Unit calculator: exact arithmetic on fractions with dimensions."""

import re
import sys
from dataclasses import dataclass
from fractions import Fraction

RESERVED = {"per", "to", "into", "min", "max", "abs"}
TOKEN = re.compile(r"[0-9]+(?:\.[0-9]+)?|[A-Za-z_]+|[-+*/^(),=]")
MAX_TOKEN_LENGTH = 12
MAX_EXPONENT = 20
OVERFLOW_LIMIT = 10**60
DECIMALS = 6

# A parenthesis costs several stack frames and a line may hold 200 of them.
RECURSION_LIMIT = 10_000


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


# --- Values -----------------------------------------------------------------


@dataclass(frozen=True)
class Quantity:
    number: Fraction
    dimension: dict[str, int]  # base name -> nonzero power

    def __str__(self):
        parts = [format_number(self.number)]
        for base, power in sorted(self.dimension.items()):
            parts.append(base if power == 1 else f"{base}^{power}")
        return " ".join(parts)


def format_number(number):
    """Round to DECIMALS places, halves away from zero, without padding."""
    scale = 10**DECIMALS
    scaled = int(abs(number) * scale + Fraction(1, 2))
    whole, decimals = divmod(scaled, scale)
    text = str(whole)
    if decimals:
        text += "." + f"{decimals:0{DECIMALS}}".rstrip("0")
    return "-" + text if number < 0 and scaled else text


def combine_dimensions(left, right, sign):
    """Add (sign 1) or subtract (sign -1) the powers of two dimensions."""
    powers = dict(left)
    for base, power in right.items():
        powers[base] = powers.get(base, 0) + sign * power
    return {base: power for base, power in powers.items() if power}


def multiply(left, right):
    return Quantity(
        left.number * right.number,
        combine_dimensions(left.dimension, right.dimension, 1),
    )


def divide(left, right):
    if right.number == 0:
        raise CommandError("division by zero")
    return Quantity(
        left.number / right.number,
        combine_dimensions(left.dimension, right.dimension, -1),
    )


def raise_to_power(base, exponent):
    if base.number == 0 and exponent < 0:
        raise CommandError("division by zero")
    dimension = {name: power * exponent for name, power in base.dimension.items()}
    return Quantity(base.number**exponent, dimension if exponent else {})


def require_same_dimension(quantities):
    first = quantities[0]
    if any(other.dimension != first.dimension for other in quantities[1:]):
        raise CommandError("dimension mismatch")


def check_overflow(quantity):
    number = quantity.number
    if max(abs(number.numerator), number.denominator) >= OVERFLOW_LIMIT:
        raise CommandError("overflow")
    return quantity


# --- Expressions ------------------------------------------------------------


@dataclass(frozen=True)
class Number:
    text: str

    def __str__(self):
        return self.text

    def evaluate(self, definitions):
        return Quantity(Fraction(self.text), {})


@dataclass(frozen=True)
class Name:
    name: str

    def __str__(self):
        return self.name

    def evaluate(self, definitions):
        return definitions.look_up(self.name).value


@dataclass(frozen=True)
class Power:
    base: object
    exponent: str  # as written, with its sign

    def __str__(self):
        return f"(^ {self.base} {self.exponent})"

    def evaluate(self, definitions):
        base = self.base.evaluate(definitions)
        return check_overflow(raise_to_power(base, int(self.exponent)))


@dataclass(frozen=True)
class Operation:
    """An operator, juxtaposition (".") or function applied to its operands."""

    operator: str
    operands: tuple

    def __str__(self):
        return f"({' '.join([self.operator, *map(str, self.operands)])})"

    def evaluate(self, definitions):
        values = [operand.evaluate(definitions) for operand in self.operands]
        return check_overflow(self.apply(values))

    def apply(self, values):
        first = values[0]
        match self.operator:
            case "*" | ".":
                return multiply(*values)
            case "/":
                return divide(*values)
            case "neg":
                return Quantity(-first.number, first.dimension)
            case "abs":
                return Quantity(abs(first.number), first.dimension)

        require_same_dimension(values)
        numbers = [value.number for value in values]
        match self.operator:
            case "+":
                result = numbers[0] + numbers[1]
            case "-":
                result = numbers[0] - numbers[1]
            case "min":
                result = min(numbers)
            case "max":
                result = max(numbers)
            case _:
                raise ValueError(f"unexpected operator {self.operator}")
        return Quantity(result, first.dimension)


# --- Parsing ----------------------------------------------------------------


def tokenize(text):
    tokens = []
    position = 0
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        match = TOKEN.match(text, position)
        if not match or len(match[0].replace(".", "")) > MAX_TOKEN_LENGTH:
            raise CommandError("syntax")
        tokens.append(match[0])
        position = match.end()
    return tokens


def is_number(token):
    return token[:1].isdigit()


def is_name(token):
    return (token[:1].isalpha() or token[:1] == "_") and token not in RESERVED


class Parser:
    """Recursive descent over the tokens of one line; "" marks the end."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    @property
    def current(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return ""

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def expect(self, token):
        if self.current != token:
            raise CommandError("syntax")
        self.advance()

    def expect_end(self):
        self.expect("")

    def name(self):
        if not is_name(self.current):
            raise CommandError("syntax")
        return self.advance()

    def names_to_end(self):
        names = [self.name()]
        while self.current:
            names.append(self.name())
        return names

    def expression(self):
        left = self.term()
        while self.current in ("+", "-"):
            operator = self.advance()
            left = Operation(operator, (left, self.term()))
        return left

    def term(self):
        left = self.unary()
        while self.current in ("*", "/", "per"):
            operator = "*" if self.advance() == "*" else "/"
            left = Operation(operator, (left, self.unary()))
        return left

    def unary(self):
        if self.current == "-":
            self.advance()
            return Operation("neg", (self.unary(),))
        return self.juxtaposition()

    def juxtaposition(self):
        left = self.power()
        while is_name(self.current) or self.current == "(":
            left = Operation(".", (left, self.power()))
        return left

    def power(self):
        base = self.atom()
        if self.current != "^":
            return base
        self.advance()
        sign = self.advance() if self.current == "-" else ""
        digits = self.advance()
        if not digits.isdigit() or int(digits) > MAX_EXPONENT:
            raise CommandError("syntax")
        return Power(base, sign + digits)

    def atom(self):
        token = self.advance()
        if is_number(token):
            return Number(token)
        if is_name(token):
            return Name(token)
        if token == "(":
            inner = self.expression()
            self.expect(")")
            return inner
        if token == "abs":
            self.expect("(")
            argument = self.expression()
            self.expect(")")
            return Operation("abs", (argument,))
        if token in ("min", "max"):
            return Operation(token, self.two_or_more_arguments())
        raise CommandError("syntax")

    def two_or_more_arguments(self):
        self.expect("(")
        arguments = [self.expression()]
        self.expect(",")
        arguments.append(self.expression())
        while self.current == ",":
            self.advance()
            arguments.append(self.expression())
        self.expect(")")
        return tuple(arguments)


def names_in(expression):
    """Yield every name mentioned in an expression."""
    match expression:
        case Name(name):
            yield name
        case Power(base, _):
            yield from names_in(base)
        case Operation(_, operands):
            for operand in operands:
                yield from names_in(operand)


# --- Definitions and commands -----------------------------------------------


@dataclass(frozen=True)
class Definition:
    kind: str  # base, unit, prefix or let
    value: Quantity
    text: str  # as printed when defined
    uses: frozenset[str] = frozenset()  # definitions its expression mentioned

    @property
    def is_unit(self):
        return self.kind in ("base", "unit")


@dataclass(frozen=True)
class Meaning:
    """What a name stands for: a definition or a prefixed unit."""

    value: Quantity
    is_unit: bool
    parts: tuple[str, ...]  # the defined names it is made of


class Definitions:
    def __init__(self):
        self.by_name = {}

    def look_up(self, name):
        if name in self.by_name:
            definition = self.by_name[name]
            return Meaning(definition.value, definition.is_unit, (name,))
        for length in range(len(name) - 1, 0, -1):
            prefix = self.by_name.get(name[:length])
            unit = self.by_name.get(name[length:])
            if prefix and unit and prefix.kind == "prefix" and unit.is_unit:
                value = multiply(prefix.value, unit.value)
                return Meaning(value, True, (name[:length], name[length:]))
        raise CommandError(f"unknown {name}")

    def parts_mentioned(self, expression):
        return frozenset(
            part for name in names_in(expression) for part in self.look_up(name).parts
        )


class Calculator:
    """Runs commands; each one parses its whole line before acting."""

    def __init__(self):
        self.definitions = Definitions()
        self.commands = {
            "base": self.base,
            "unit": lambda parser: self.define("unit", parser),
            "prefix": lambda parser: self.define("prefix", parser),
            "let": lambda parser: self.define("let", parser),
            "drop": self.drop,
            "show": self.show,
            "tree": self.tree,
            "convert": self.convert,
            "split": self.split,
            "list": self.list,
        }

    def execute(self, line):
        """Run one command line and return the text it prints."""
        command, _, rest = line.strip(" ").partition(" ")
        if command not in self.commands:
            raise CommandError("unknown command")
        return self.commands[command](Parser(tokenize(rest)))

    def base(self, parser):
        name = parser.name()
        parser.expect_end()
        self.require_free("base", name)
        text = f"base {name}"
        value = Quantity(Fraction(1), {name: 1})
        self.definitions.by_name[name] = Definition("base", value, text)
        return text

    def define(self, kind, parser):
        name = parser.name()
        parser.expect("=")
        expression = parser.expression()
        parser.expect_end()

        self.require_free(kind, name)
        value = expression.evaluate(self.definitions)
        if kind == "prefix" and value.dimension:
            raise CommandError("dimension mismatch")
        if kind != "let" and value.number <= 0:
            raise CommandError("must be positive")

        text = f"{kind} {name} = {value}"
        uses = self.definitions.parts_mentioned(expression)
        self.definitions.by_name[name] = Definition(kind, value, text, uses)
        return text

    def require_free(self, kind, name):
        existing = self.definitions.by_name.get(name)
        if existing and not (kind == existing.kind == "let"):
            raise CommandError(f"{name} already defined")

    def drop(self, parser):
        name = parser.name()
        parser.expect_end()
        by_name = self.definitions.by_name
        if name not in by_name:
            raise CommandError(f"unknown {name}")
        users = [
            other
            for other, definition in by_name.items()
            if other != name and name in definition.uses
        ]
        if users:
            raise CommandError(f"{name} is used by {min(users)}")
        del by_name[name]
        return f"drop {name}"

    def show(self, parser):
        expression = parser.expression()
        parser.expect_end()
        return str(expression.evaluate(self.definitions))

    def tree(self, parser):
        expression = parser.expression()
        parser.expect_end()
        return str(expression)

    def convert(self, parser):
        source = parser.expression()
        parser.expect("to")
        target_tokens = parser.tokens[parser.position :]
        target = parser.expression()
        parser.expect_end()

        value = source.evaluate(self.definitions)
        unit = target.evaluate(self.definitions)
        require_same_dimension([value, unit])
        ratio = divide(value, unit)
        return " ".join([format_number(ratio.number), *target_tokens])

    def split(self, parser):
        expression = parser.expression()
        parser.expect("into")
        names = parser.names_to_end()

        value = expression.evaluate(self.definitions)
        sizes = [self.unit_size(name, value) for name in names]
        if any(size <= following for size, following in zip(sizes, sizes[1:])):
            raise CommandError("units must decrease")

        remaining = abs(value.number)
        parts = []
        for name, size in zip(names[:-1], sizes[:-1]):
            count, remaining = divmod(remaining, size)
            parts.append(f"{count} {name}")
        parts.append(f"{format_number(remaining / sizes[-1])} {names[-1]}")
        sign = "-" if value.number < 0 else ""
        return sign + " ".join(parts)

    def unit_size(self, name, value):
        """Return the size of a unit that can measure the value."""
        meaning = self.definitions.look_up(name)
        if not meaning.is_unit:
            raise CommandError(f"{name} is not a unit")
        require_same_dimension([value, meaning.value])
        return meaning.value.number

    def list(self, parser):
        parser.expect_end()
        by_name = self.definitions.by_name
        return "\n".join(by_name[name].text for name in sorted(by_name)) or "empty"


def main():
    sys.setrecursionlimit(RECURSION_LIMIT)
    calculator = Calculator()
    for line in sys.stdin.read().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            print(calculator.execute(line))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
