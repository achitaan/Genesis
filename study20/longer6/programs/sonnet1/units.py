"""Calculator with units: reads commands on stdin, writes results to stdout."""

import re
import sys
from dataclasses import dataclass
from fractions import Fraction

RESERVED = {"per", "to", "into", "min", "max", "abs"}
TOKEN = re.compile(
    r" *(?:(?P<number>[0-9]+(?:\.[0-9]+)?)|(?P<word>[A-Za-z_]+)"
    r"|(?P<symbol>[-+*/^(),=]))"
)
MAX_TOKEN = 12
MAX_EXPONENT = 20
OVERFLOW_LIMIT = 10 ** 60


class CalcError(Exception):
    pass


def syntax_error():
    return CalcError("syntax")


@dataclass(frozen=True)
class Token:
    kind: str  # "number", "name", or the reserved word / symbol itself
    text: str


def tokenize(text):
    text = text.rstrip(" ")
    tokens = []
    pos = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            raise syntax_error()
        pos = match.end()
        kind = match.lastgroup
        word = match[kind]
        if kind == "number":
            if len(word.replace(".", "")) > MAX_TOKEN:
                raise syntax_error()
        elif kind == "word":
            if len(word) > MAX_TOKEN:
                raise syntax_error()
            kind = word if word in RESERVED else "name"
        else:
            kind = word
        tokens.append(Token(kind, word))
    return tokens


# ---------------------------------------------------------------- Parsing

@dataclass
class Number:
    text: str


@dataclass
class Name:
    text: str


@dataclass
class Power:
    base: object
    exponent: str  # as written, possibly with a leading "-"


@dataclass
class Operation:
    op: str  # + - * / . neg abs min max
    args: list


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos].kind if self.pos < len(self.tokens) else None

    def take(self):
        if self.pos >= len(self.tokens):
            raise syntax_error()
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def expect(self, kind):
        token = self.take()
        if token.kind != kind:
            raise syntax_error()
        return token

    def end(self):
        if self.pos != len(self.tokens):
            raise syntax_error()

    def expression(self):
        node = self.term()
        while self.peek() in ("+", "-"):
            op = self.take().kind
            node = Operation(op, [node, self.term()])
        return node

    def term(self):
        node = self.unary()
        while self.peek() in ("*", "/", "per"):
            op = self.take().kind
            node = Operation("/" if op == "per" else op, [node, self.unary()])
        return node

    def unary(self):
        if self.peek() == "-":
            self.take()
            return Operation("neg", [self.unary()])
        return self.juxtaposition()

    def juxtaposition(self):
        node = self.power()
        while self.peek() in ("name", "("):
            node = Operation(".", [node, self.power()])
        return node

    def power(self):
        node = self.atom()
        if self.peek() != "^":
            return node
        self.take()
        sign = ""
        if self.peek() == "-":
            sign = self.take().text
        digits = self.expect("number").text
        if "." in digits or int(digits) > MAX_EXPONENT:
            raise syntax_error()
        return Power(node, sign + digits)

    def atom(self):
        token = self.take()
        if token.kind == "number":
            return Number(token.text)
        if token.kind == "name":
            return Name(token.text)
        if token.kind == "(":
            node = self.expression()
            self.expect(")")
            return node
        if token.kind in ("abs", "min", "max"):
            self.expect("(")
            args = [self.expression()]
            if token.kind != "abs":
                self.expect(",")
                args.append(self.expression())
                while self.peek() == ",":
                    self.take()
                    args.append(self.expression())
            self.expect(")")
            return Operation(token.kind, args)
        raise syntax_error()


def tree_text(node):
    if isinstance(node, (Number, Name)):
        return node.text
    if isinstance(node, Power):
        return f"(^ {tree_text(node.base)} {node.exponent})"
    return f"({node.op} {' '.join(map(tree_text, node.args))})"


# ---------------------------------------------------------------- Values

@dataclass(frozen=True)
class Quantity:
    number: Fraction
    dim: tuple = ()  # sorted (base name, nonzero power) pairs

    def times(self, other, sign=1):
        """Product of self and other ** sign (no overflow check)."""
        powers = dict(self.dim)
        for base, power in other.dim:
            powers[base] = powers.get(base, 0) + sign * power
        dim = tuple(sorted((b, p) for b, p in powers.items() if p))
        number = self.number * other.number if sign == 1 else self.number / other.number
        return Quantity(number, dim)

    def __str__(self):
        units = "".join(
            f" {base}" if power == 1 else f" {base}^{power}"
            for base, power in self.dim
        )
        return format_number(self.number) + units


def format_number(value):
    scaled = abs(value) * 10 ** 6
    rounded = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    whole, fraction = divmod(rounded, 10 ** 6)
    text = str(whole)
    if fraction:
        text += "." + f"{fraction:06d}".rstrip("0")
    return "-" + text if value < 0 and rounded else text


def checked(quantity):
    number = quantity.number
    if abs(number.numerator) >= OVERFLOW_LIMIT or number.denominator >= OVERFLOW_LIMIT:
        raise CalcError("overflow")
    return quantity


def apply(op, values):
    first = values[0]
    if op == "neg":
        return Quantity(-first.number, first.dim)
    if op == "abs":
        return Quantity(abs(first.number), first.dim)
    if op in ("+", "-", "min", "max") and any(v.dim != first.dim for v in values):
        raise CalcError("dimension mismatch")
    if op in ("min", "max"):
        choose = min if op == "min" else max
        return choose(values, key=lambda v: v.number)
    second = values[1]
    if op == "+":
        return Quantity(first.number + second.number, first.dim)
    if op == "-":
        return Quantity(first.number - second.number, first.dim)
    if op == "/":
        if not second.number:
            raise CalcError("division by zero")
        return first.times(second, -1)
    return first.times(second)  # "*" and "."


def raise_to(value, exponent):
    if exponent < 0 and not value.number:
        raise CalcError("division by zero")
    dim = tuple((b, p * exponent) for b, p in value.dim if exponent)
    return Quantity(value.number ** exponent, dim)


# ---------------------------------------------------------------- Definitions

@dataclass
class Definition:
    sort: str  # base, unit, prefix or let
    value: Quantity
    mentions: set
    line: str


class Calculator:
    def __init__(self):
        self.definitions = {}

    def resolve(self, name):
        """The defined names that make up NAME (one, or prefix and unit)."""
        if name in self.definitions:
            return (name,)
        for length in range(len(name) - 1, 0, -1):
            head, tail = name[:length], name[length:]
            if (head in self.definitions and self.definitions[head].sort == "prefix"
                    and tail in self.definitions
                    and self.definitions[tail].sort in ("base", "unit")):
                return (head, tail)
        raise CalcError(f"unknown {name}")

    def lookup(self, name, mentions=None):
        parts = self.resolve(name)
        if mentions is not None:
            mentions.update(parts)
        value = self.definitions[parts[0]].value
        for part in parts[1:]:
            value = value.times(self.definitions[part].value)
        return value

    def evaluate(self, node, mentions=None):
        if isinstance(node, Number):
            return Quantity(Fraction(node.text))
        if isinstance(node, Name):
            return self.lookup(node.text, mentions)
        if isinstance(node, Power):
            base = self.evaluate(node.base, mentions)
            return checked(raise_to(base, int(node.exponent)))
        values = [self.evaluate(arg, mentions) for arg in node.args]
        return checked(apply(node.op, values))

    # Each command parses the whole line first and only then acts.

    def cmd_base(self, parser):
        name = parser.expect("name").text
        parser.end()
        self.check_free(name, "base")
        line = f"base {name}"
        value = Quantity(Fraction(1), ((name, 1),))
        self.definitions[name] = Definition("base", value, set(), line)
        return line

    def check_free(self, name, sort):
        existing = self.definitions.get(name)
        if existing and not (sort == "let" and existing.sort == "let"):
            raise CalcError(f"{name} already defined")

    def define(self, sort, parser):
        name = parser.expect("name").text
        parser.expect("=")
        node = parser.expression()
        parser.end()
        self.check_free(name, sort)
        mentions = set()
        value = self.evaluate(node, mentions)
        if sort == "prefix" and value.dim:
            raise CalcError("dimension mismatch")
        if sort != "let" and value.number <= 0:
            raise CalcError("must be positive")
        line = f"{sort} {name} = {value}"
        self.definitions[name] = Definition(sort, value, mentions, line)
        return line

    def cmd_unit(self, parser):
        return self.define("unit", parser)

    def cmd_prefix(self, parser):
        return self.define("prefix", parser)

    def cmd_let(self, parser):
        return self.define("let", parser)

    def cmd_drop(self, parser):
        name = parser.expect("name").text
        parser.end()
        if name not in self.definitions:
            raise CalcError(f"unknown {name}")
        users = [other for other, d in self.definitions.items()
                 if other != name and name in d.mentions]
        if users:
            raise CalcError(f"{name} is used by {min(users)}")
        del self.definitions[name]
        return f"drop {name}"

    def cmd_show(self, parser):
        node = parser.expression()
        parser.end()
        return str(self.evaluate(node))

    def cmd_tree(self, parser):
        node = parser.expression()
        parser.end()
        return tree_text(node)

    def cmd_convert(self, parser):
        source = parser.expression()
        parser.expect("to")
        start = parser.pos
        target = parser.expression()
        parser.end()
        value = self.evaluate(source)
        unit = self.evaluate(target)
        if value.dim != unit.dim:
            raise CalcError("dimension mismatch")
        if not unit.number:
            raise CalcError("division by zero")
        written = " ".join(t.text for t in parser.tokens[start:])
        return f"{format_number(value.number / unit.number)} {written}"

    def cmd_split(self, parser):
        node = parser.expression()
        parser.expect("into")
        names = [parser.expect("name").text]
        while parser.peek() is not None:
            names.append(parser.expect("name").text)
        value = self.evaluate(node)
        sizes = []
        for name in names:
            parts = self.resolve(name)
            if len(parts) == 1 and self.definitions[name].sort in ("prefix", "let"):
                raise CalcError(f"{name} is not a unit")
            unit = self.lookup(name)
            if unit.dim != value.dim:
                raise CalcError("dimension mismatch")
            sizes.append(unit.number)
        if any(a <= b for a, b in zip(sizes, sizes[1:])):
            raise CalcError("units must decrease")

        rest = abs(value.number)
        words = []
        for name, size in zip(names[:-1], sizes):
            count = rest // size
            rest -= count * size
            words += [str(count), name]
        words += [format_number(rest / sizes[-1]), names[-1]]
        return ("-" if value.number < 0 else "") + " ".join(words)

    def cmd_list(self, parser):
        parser.end()
        if not self.definitions:
            return "empty"
        return "\n".join(self.definitions[n].line for n in sorted(self.definitions))

    def run(self, line):
        command, _, rest = line.lstrip(" ").partition(" ")
        handler = getattr(self, "cmd_" + command, None)
        if handler is None:
            raise CalcError("unknown command")
        return handler(Parser(tokenize(rest)))


def main():
    # Deeply nested parentheses on a 200 character line need extra stack.
    sys.setrecursionlimit(10000)
    calculator = Calculator()
    for line in sys.stdin.read().split("\n"):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            print(calculator.run(line))
        except CalcError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
