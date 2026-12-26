"""Calculator with units: reads one command per line from standard input."""

import re
import sys
from dataclasses import dataclass
from fractions import Fraction

RESERVED = {"per", "to", "into", "min", "max", "abs"}
TOKEN = re.compile(r" *(?:([0-9]+(?:\.[0-9]+)?)|([A-Za-z_]+)|([-+*/^(),=]))")
LIMIT = 10**60  # first magnitude with more than 60 digits


class CalcError(Exception):
    pass


def syntax_error():
    return CalcError("syntax")


@dataclass(frozen=True)
class Token:
    kind: str  # "number", "name" or "symbol" (which includes reserved words)
    text: str


def tokenize(text):
    tokens = []
    text = text.rstrip(" ")
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise syntax_error()
        number, name, symbol = match.groups()
        if number:
            if len(number.replace(".", "")) > 12:
                raise syntax_error()
            tokens.append(Token("number", number))
        elif name:
            if len(name) > 12:
                raise syntax_error()
            tokens.append(Token("symbol" if name in RESERVED else "name", name))
        else:
            tokens.append(Token("symbol", symbol))
        position = match.end()
    return tokens


# Syntax tree nodes are tuples:
#   ("num", text), ("name", text), ("neg", a), ("^", a, exponent_text),
#   ("+" | "-" | "*" | "/" | ".", a, b), ("abs" | "min" | "max", a, ...)
class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return Token("end", "")

    def take(self):
        token = self.peek()
        self.position += 1
        return token

    def accept(self, *symbols):
        token = self.peek()
        if token.kind == "symbol" and token.text in symbols:
            self.position += 1
            return token.text
        return None

    def expect(self, symbol):
        if not self.accept(symbol):
            raise syntax_error()

    def name(self):
        token = self.take()
        if token.kind != "name":
            raise syntax_error()
        return token.text

    def end(self):
        if self.position < len(self.tokens):
            raise syntax_error()

    def expression(self):
        node = self.term()
        while operator := self.accept("+", "-"):
            node = (operator, node, self.term())
        return node

    def term(self):
        node = self.unary()
        while operator := self.accept("*", "/", "per"):
            node = ("/" if operator == "per" else operator, node, self.unary())
        return node

    def unary(self):
        if self.accept("-"):
            return ("neg", self.unary())
        return self.juxtaposition()

    def juxtaposition(self):
        node = self.power()
        while self.peek().kind == "name" or self.peek().text == "(":
            node = (".", node, self.power())
        return node

    def power(self):
        node = self.atom()
        if not self.accept("^"):
            return node
        sign = self.accept("-") or ""
        token = self.take()
        if token.kind != "number" or "." in token.text or int(token.text) > 20:
            raise syntax_error()
        return ("^", node, sign + token.text)

    def atom(self):
        token = self.take()
        if token.kind == "number":
            return ("num", token.text)
        if token.kind == "name":
            return ("name", token.text)
        if token.text == "(":
            node = self.expression()
            self.expect(")")
            return node
        if token.text in ("abs", "min", "max"):
            self.expect("(")
            arguments = [self.expression()]
            while token.text != "abs" and self.accept(","):
                arguments.append(self.expression())
            self.expect(")")
            if token.text != "abs" and len(arguments) < 2:
                raise syntax_error()
            return (token.text, *arguments)
        raise syntax_error()


def show_tree(node):
    kind = node[0]
    if kind in ("num", "name"):
        return node[1]
    if kind == "^":
        return f"(^ {show_tree(node[1])} {node[2]})"
    return f"({kind} {' '.join(map(show_tree, node[1:]))})"


@dataclass(frozen=True)
class Quantity:
    number: Fraction
    dimension: tuple = ()  # sorted (base name, nonzero power) pairs

    def __mul__(self, other):
        return Quantity(self.number * other.number,
                        combine(self.dimension, other.dimension, 1))

    def __truediv__(self, other):
        if other.number == 0:
            raise CalcError("division by zero")
        return Quantity(self.number / other.number,
                        combine(self.dimension, other.dimension, -1))

    def __pow__(self, exponent):
        if self.number == 0 and exponent < 0:
            raise CalcError("division by zero")
        dimension = tuple((base, power * exponent)
                          for base, power in self.dimension if exponent)
        return Quantity(self.number**exponent, dimension)


def combine(left, right, sign):
    powers = dict(left)
    for base, power in right:
        powers[base] = powers.get(base, 0) + sign * power
    return tuple(sorted((base, power) for base, power in powers.items() if power))


def require_same_dimension(first, *others):
    if any(other.dimension != first.dimension for other in others):
        raise CalcError("dimension mismatch")


def format_number(number):
    millionths, remainder = divmod(abs(number.numerator) * 10**6, number.denominator)
    if 2 * remainder >= number.denominator:
        millionths += 1
    whole, fraction = divmod(millionths, 10**6)
    text = f"{whole}.{fraction:06d}".rstrip("0").rstrip(".")
    return "-" + text if number < 0 and millionths else text


def format_quantity(quantity):
    parts = [format_number(quantity.number)]
    parts += [base if power == 1 else f"{base}^{power}"
              for base, power in quantity.dimension]
    return " ".join(parts)


@dataclass
class Definition:
    sort: str  # "base", "unit", "prefix" or "let"
    value: Quantity
    mentions: set
    line: str


class Calculator:
    def __init__(self):
        self.definitions = {}

    def lookup(self, name):
        """Return (value, sort, names used). A prefixed name counts as a unit."""
        if name in self.definitions:
            definition = self.definitions[name]
            return definition.value, definition.sort, {name}
        # Try prefixes from longest to shortest.
        for cut in range(len(name) - 1, 0, -1):
            prefix = self.definitions.get(name[:cut])
            rest = self.definitions.get(name[cut:])
            if (prefix and prefix.sort == "prefix"
                    and rest and rest.sort in ("base", "unit")):
                return prefix.value * rest.value, "unit", {name[:cut], name[cut:]}
        raise CalcError(f"unknown {name}")

    def evaluate(self, node, mentions):
        kind = node[0]
        if kind == "num":
            return Quantity(Fraction(node[1]))
        if kind == "name":
            value, _, used = self.lookup(node[1])
            mentions.update(used)
            return value

        if kind == "^":
            result = self.evaluate(node[1], mentions) ** int(node[2])
        else:
            values = [self.evaluate(child, mentions) for child in node[1:]]
            result = apply(kind, values)

        if (abs(result.number.numerator) >= LIMIT
                or result.number.denominator >= LIMIT):
            raise CalcError("overflow")
        return result

    def execute(self, command, rest):
        """Run one command and return the line to print."""
        handler = {
            "base": self.base,
            "unit": self.define,
            "prefix": self.define,
            "let": self.define,
            "drop": self.drop,
            "show": self.show,
            "tree": self.tree,
            "convert": self.convert,
            "split": self.split,
            "list": self.list_definitions,
        }.get(command)
        if handler is None:
            raise CalcError("unknown command")
        tokens = tokenize(rest)
        if handler == self.define:
            return self.define(command, Parser(tokens))
        if handler == self.convert:
            return self.convert(tokens)
        return handler(Parser(tokens))

    def check_free(self, name, sort):
        old = self.definitions.get(name)
        if old and not (sort == old.sort == "let"):
            raise CalcError(f"{name} already defined")

    def base(self, parser):
        name = parser.name()
        parser.end()
        self.check_free(name, "base")
        line = f"base {name}"
        value = Quantity(Fraction(1), ((name, 1),))
        self.definitions[name] = Definition("base", value, set(), line)
        return line

    def define(self, sort, parser):
        name = parser.name()
        parser.expect("=")
        node = parser.expression()
        parser.end()
        self.check_free(name, sort)
        mentions = set()
        value = self.evaluate(node, mentions)
        if sort == "prefix" and value.dimension:
            raise CalcError("dimension mismatch")
        if sort != "let" and value.number <= 0:
            raise CalcError("must be positive")
        line = f"{sort} {name} = {format_quantity(value)}"
        self.definitions[name] = Definition(sort, value, mentions, line)
        return line

    def drop(self, parser):
        name = parser.name()
        parser.end()
        if name not in self.definitions:
            raise CalcError(f"unknown {name}")
        users = [other for other, definition in self.definitions.items()
                 if other != name and name in definition.mentions]
        if users:
            raise CalcError(f"{name} is used by {min(users)}")
        del self.definitions[name]
        return f"drop {name}"

    def show(self, parser):
        node = parser.expression()
        parser.end()
        return format_quantity(self.evaluate(node, set()))

    def tree(self, parser):
        node = parser.expression()
        parser.end()
        return show_tree(node)

    def convert(self, tokens):
        parser = Parser(tokens)
        source = parser.expression()
        parser.expect("to")
        start = parser.position
        target = parser.expression()
        parser.end()
        amount = self.evaluate(source, set())
        unit = self.evaluate(target, set())
        require_same_dimension(amount, unit)
        ratio = (amount / unit).number
        written = " ".join(token.text for token in tokens[start:])
        return f"{format_number(ratio)} {written}"

    def split(self, parser):
        node = parser.expression()
        parser.expect("into")
        names = [parser.name()]
        while parser.peek().kind != "end":
            names.append(parser.name())
        total = self.evaluate(node, set())

        sizes = []
        for name in names:
            value, sort, _ = self.lookup(name)
            if sort in ("prefix", "let"):
                raise CalcError(f"{name} is not a unit")
            require_same_dimension(total, value)
            sizes.append(value.number)
        if any(larger <= smaller for larger, smaller in zip(sizes, sizes[1:])):
            raise CalcError("units must decrease")

        left = abs(total.number)
        parts = []
        for name, size in zip(names[:-1], sizes[:-1]):
            count, left = divmod(left, size)
            parts.append(f"{count} {name}")
        parts.append(f"{format_number(left / sizes[-1])} {names[-1]}")
        sign = "-" if total.number < 0 else ""
        return sign + " ".join(parts)

    def list_definitions(self, parser):
        parser.end()
        if not self.definitions:
            return "empty"
        return "\n".join(self.definitions[name].line
                         for name in sorted(self.definitions))


def apply(operator, values):
    """Apply an operator or function (other than ^) to evaluated operands."""
    if operator == "neg":
        return Quantity(-values[0].number, values[0].dimension)
    if operator == "abs":
        return Quantity(abs(values[0].number), values[0].dimension)
    if operator in ("min", "max"):
        require_same_dimension(*values)
        choose = min if operator == "min" else max
        return choose(values, key=lambda value: value.number)
    left, right = values
    if operator in ("+", "-"):
        require_same_dimension(left, right)
        if operator == "+":
            return Quantity(left.number + right.number, left.dimension)
        return Quantity(left.number - right.number, left.dimension)
    if operator == "/":
        return left / right
    return left * right  # "*" or juxtaposition


def main():
    sys.setrecursionlimit(10_000)  # deeply nested brackets within one line
    calculator = Calculator()
    for line in sys.stdin.read().splitlines():
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        command, _, rest = stripped.partition(" ")
        try:
            print(calculator.execute(command, rest))
        except CalcError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
