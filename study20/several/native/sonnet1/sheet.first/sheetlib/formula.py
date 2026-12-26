"""The language of formulas: tokens and a parser."""
from fractions import Fraction

from sheetlib.address import Area
from sheetlib.address import LETTERS
from sheetlib.address import DIGITS
from sheetlib.address import parse_cell

SIGNS = ["<>", "<=", ">=", "=", "<", ">", "&", "+", "-", "*", "/", "(", ")", ","]
COMPARISONS = ["=", "<>", "<", "<=", ">", ">="]
MAX_DEPTH = 150


class BadFormula(Exception):
    pass


class Corner:
    """One corner of a reference as written."""

    def __init__(self, column, row, column_fixed, row_fixed):
        self.column = column
        self.row = row
        self.column_fixed = column_fixed
        self.row_fixed = row_fixed


class Token:
    """`kind` is sign, number, text, ref, name, deadref or end."""

    def __init__(self, kind, text, start, end):
        self.kind = kind
        self.text = text
        self.start = start
        self.end = end
        self.corners = []


class Node:
    """A part of a formula.

    `kind` is number, text, truth, ref, deadref, negate, chain, compare or call.
    A chain holds operands and, between them, the operators.
    """

    def __init__(self, kind):
        self.kind = kind
        self.number = Fraction(0)
        self.text = ""
        self.children = []
        self.operators = []
        self.area = None


def read_corner(text, position):
    """A corner at `position`: (Corner, end) or None."""
    column_fixed = text[position:position + 1] == "$"
    if column_fixed:
        position += 1
    if position >= len(text) or text[position] not in LETTERS:
        return None
    column = LETTERS.index(text[position])
    position += 1
    row_fixed = text[position:position + 1] == "$"
    if row_fixed:
        position += 1
    if position >= len(text) or text[position] not in DIGITS or text[position] == "0":
        return None
    end = position + 1
    while end < len(text) and end < position + 3 and text[end] in DIGITS:
        end += 1
    row = int(text[position:end])
    return (Corner(column, row, column_fixed, row_fixed), end)


def read_reference(text, position):
    """A cell or area at `position` as a token, or None."""
    first = read_corner(text, position)
    if first is None:
        return None
    corner, end = first
    corners = [corner]
    if text[end:end + 1] == ":":
        second = read_corner(text, end + 1)
        if second is None:
            return None
        corners.append(second[0])
        end = second[1]
    token = Token("ref", text[position:end], position, end)
    token.corners = corners
    return token


def skip_spaces(text, position):
    while position < len(text) and text[position].isspace():
        position += 1
    return position


def read_word(text, position):
    """A function name, TRUE, FALSE or a reference."""
    end = position
    while end < len(text) and text[end] in LETTERS:
        end += 1
    if end > position:
        after = skip_spaces(text, end)
        if text[after:after + 1] == "(":
            return Token("name", text[position:end], position, end)
        word = text[position:end]
        if word == "TRUE" or word == "FALSE":
            return Token("name", word, position, end)
    token = read_reference(text, position)
    if token is None:
        raise BadFormula()
    return token


def read_number(text, position):
    end = position
    while end < len(text) and text[end] in DIGITS:
        end += 1
    if text[end:end + 1] == ".":
        dot = end
        end += 1
        while end < len(text) and text[end] in DIGITS:
            end += 1
        if end == dot + 1:
            raise BadFormula()
    return Token("number", text[position:end], position, end)


def read_string(text, position):
    content = ""
    end = position + 1
    while end < len(text):
        if text[end] != '"':
            content += text[end]
            end += 1
        elif text[end + 1:end + 2] == '"':
            content += '"'
            end += 2
        else:
            return Token("text", content, position, end + 1)
    raise BadFormula()


def read_sign(text, position):
    for sign in SIGNS:
        if text.startswith(sign, position):
            return Token("sign", sign, position, position + len(sign))
    raise BadFormula()


def tokenize(text):
    tokens = []
    position = skip_spaces(text, 0)
    while position < len(text):
        char = text[position]
        if char in DIGITS:
            token = read_number(text, position)
        elif char == '"':
            token = read_string(text, position)
        elif char == "$" or char in LETTERS:
            token = read_word(text, position)
        elif text.startswith("#REF!", position):
            token = Token("deadref", "#REF!", position, position + 5)
        else:
            token = read_sign(text, position)
        tokens.append(token)
        position = skip_spaces(text, token.end)
    tokens.append(Token("end", "", position, position))
    return tokens


def area_of(corners):
    first = corners[0]
    last = corners[-1]
    return Area(first.row * 100 + first.column, last.row * 100 + last.column)


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.depth = 0
        self.areas = []

    def peek_sign(self):
        token = self.tokens[self.position]
        return token.text if token.kind == "sign" else ""

    def take(self):
        token = self.tokens[self.position]
        if token.kind != "end":
            self.position += 1
        return token

    def expect(self, sign):
        if self.peek_sign() != sign:
            raise BadFormula()
        self.position += 1

    def expression(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise BadFormula()
        node = self.concatenation()
        operator = self.peek_sign()
        if operator in COMPARISONS:
            self.position += 1
            compare = Node("compare")
            compare.text = operator
            compare.children = [node, self.concatenation()]
            node = compare
        self.depth -= 1
        return node

    def concatenation(self):
        return self.chain(["&"], 0)

    def chain(self, operators, level):
        first = self.operand(level)
        if self.peek_sign() not in operators:
            return first
        node = Node("chain")
        node.children.append(first)
        while self.peek_sign() in operators:
            node.operators.append(self.take().text)
            node.children.append(self.operand(level))
        return node

    def operand(self, level):
        if level == 0:
            return self.chain(["+", "-"], 1)
        if level == 1:
            return self.chain(["*", "/"], 2)
        return self.unary()

    def unary(self):
        count = 0
        while self.peek_sign() == "-":
            self.position += 1
            count += 1
        node = self.primary()
        if count == 0:
            return node
        negation = Node("negate")
        negation.number = Fraction(1 if count % 2 == 0 else -1)
        negation.children = [node]
        return negation

    def primary(self):
        token = self.take()
        if token.kind == "number":
            node = Node("number")
            node.number = decimal_fraction(token.text)
            return node
        if token.kind == "text":
            node = Node("text")
            node.text = token.text
            return node
        if token.kind == "ref":
            node = Node("ref")
            node.area = area_of(token.corners)
            self.areas.append(node.area)
            return node
        if token.kind == "deadref":
            return Node("deadref")
        if token.kind == "name":
            return self.named(token.text)
        if token.kind == "sign" and token.text == "(":
            node = self.expression()
            self.expect(")")
            return node
        raise BadFormula()

    def named(self, name):
        if self.peek_sign() != "(":
            node = Node("truth")
            node.number = Fraction(1 if name == "TRUE" else 0)
            return node
        self.position += 1
        node = Node("call")
        node.text = name
        if self.peek_sign() == ")":
            self.position += 1
            return node
        node.children.append(self.expression())
        while self.peek_sign() == ",":
            self.position += 1
            node.children.append(self.expression())
        self.expect(")")
        return node


def decimal_fraction(text):
    """The exact value of `12`, `-3` or `-1.5`."""
    pieces = text.split(".")
    if len(pieces) == 1:
        return Fraction(int(text))
    return Fraction(int(pieces[0] + pieces[1]), 10 ** len(pieces[1]))


class Formula:
    """A parsed formula; `root` is None if it is wrong."""

    def __init__(self, root, areas, tokens):
        self.root = root
        self.areas = areas
        self.tokens = tokens


def parse_formula(text):
    """Parse the text after the `=`."""
    try:
        tokens = tokenize(text)
        parser = Parser(tokens)
        root = parser.expression()
        if parser.tokens[parser.position].kind != "end":
            raise BadFormula()
    except BadFormula:
        return Formula(None, [], [])
    return Formula(root, parser.areas, tokens)
