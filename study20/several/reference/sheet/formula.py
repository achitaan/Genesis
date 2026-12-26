"""The formula language: tokens, syntax tree, and rewriting of references."""

import re
from dataclasses import dataclass
from fractions import Fraction

from errors import REF, SYNTAX, CellError
from refs import REFERENCE, Area, parse_area

TOKEN = re.compile(rf"""\s*(?:
    (?P<number>[0-9]+(?:\.[0-9]+)?)
  | (?P<text>"(?:[^"]|"")*")
  | (?P<lost>\#REF!)
  | (?P<area>{REFERENCE}(?::{REFERENCE})?(?![A-Za-z0-9_]))
  | (?P<word>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<sign><>|<=|>=|[-+*/&=<>(),])
)""", re.VERBOSE)
FUNCTION_NAME = re.compile(r"[A-Z]+")
COMPARISONS = ("=", "<>", "<", "<=", ">", ">=")


@dataclass
class Constant:
    value: object


@dataclass
class Lost:
    """A reference to something that is gone."""


@dataclass
class Reference:
    area: Area


@dataclass
class Negative:
    operand: object


@dataclass
class Operation:
    sign: str
    left: object
    right: object


@dataclass
class Call:
    function: str
    arguments: list


def _tokens(source):
    found, position = [], 0
    source = source.rstrip()
    while position < len(source):
        match = TOKEN.match(source, position)
        if not match:
            raise CellError(SYNTAX)
        found.append((match.lastgroup, match.group(match.lastgroup), match.span(match.lastgroup)))
        position = match.end()
    return found


class _Parser:
    def __init__(self, source):
        self.tokens = _tokens(source) + [("end", "", None)]
        self.position = 0

    def take(self):
        self.position += 1
        return self.tokens[self.position - 1][:2]

    def next_is(self, *signs):
        kind, text, _ = self.tokens[self.position]
        return kind == "sign" and text in signs

    def expect(self, sign):
        if self.take() != ("sign", sign):
            raise CellError(SYNTAX)

    def whole(self):
        tree = self.comparison()
        if self.take()[0] != "end":
            raise CellError(SYNTAX)
        return tree

    def comparison(self):
        left = self.joined()
        if self.next_is(*COMPARISONS):
            return Operation(self.take()[1], left, self.joined())
        return left

    def chain(self, signs, part):
        left = part()
        while self.next_is(*signs):
            left = Operation(self.take()[1], left, part())
        return left

    def joined(self):
        return self.chain("&", self.sum)

    def sum(self):
        return self.chain("+-", self.product)

    def product(self):
        return self.chain("*/", self.factor)

    def factor(self):
        if self.next_is("-"):
            self.take()
            return Negative(self.factor())
        kind, text = self.take()
        if kind == "number":
            return Constant(Fraction(text))
        if kind == "text":
            return Constant(text[1:-1].replace('""', '"'))
        if kind == "lost":
            return Lost()
        if kind == "area":
            return Reference(parse_area(text))
        if kind == "word":
            return self.word(text)
        if (kind, text) == ("sign", "("):
            tree = self.comparison()
            self.expect(")")
            return tree
        raise CellError(SYNTAX)

    def word(self, text):
        if self.next_is("(") and FUNCTION_NAME.fullmatch(text):
            return Call(text, self.arguments())
        if text in ("TRUE", "FALSE"):
            return Constant(text == "TRUE")
        raise CellError(SYNTAX)

    def arguments(self):
        self.expect("(")
        found = []
        if not self.next_is(")"):
            found.append(self.comparison())
            while self.next_is(","):
                self.take()
                found.append(self.comparison())
        self.expect(")")
        return found


def parse(source):
    """Parse the text after the `=`; raises CellError(#SYNTAX!)."""
    return _Parser(source).whole()


def areas(tree):
    """All areas that a formula mentions."""
    if isinstance(tree, Reference):
        return [tree.area]
    if isinstance(tree, Negative):
        return areas(tree.operand)
    if isinstance(tree, Operation):
        return areas(tree.left) + areas(tree.right)
    if isinstance(tree, Call):
        return [area for argument in tree.arguments for area in areas(argument)]
    return []


def rewrite(content, change):
    """Apply change(text) to every reference of a cell's content."""
    if not content.startswith("="):
        return content
    source = content[1:]
    try:
        parse(source)
    except CellError:
        return content
    pieces, position = ["="], 0
    for kind, text, (start, end) in _tokens(source):
        if kind == "area":
            pieces += [source[position:start], change(text)]
            position = end
    return "".join(pieces) + source[position:]
