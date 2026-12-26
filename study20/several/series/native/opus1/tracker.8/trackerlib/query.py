"""The query language: tokens, and the parser that builds a tree of comparisons."""
from trackerlib import values
from trackerlib.errors import usage_error
from trackerlib.fields import is_field_name
from trackerlib.worktime import parse_time

WORD_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
OPERATORS = ["!=", "<=", ">=", "=", "~", "<", ">"]
ORDERINGS = ["<", "<=", ">", ">="]
FIELDS = [
    "id", "title", "status", "priority", "owner", "due", "label", "needs",
    "created", "updated", "worked", "blocked",
]
ORDERED_FIELDS = ["id", "priority", "due", "created", "updated", "worked"]


class Token:
    """`kind` is word, quoted, operator, ( or )."""

    def __init__(self, kind, text):
        self.kind = kind
        self.text = text


def operator_at(text, position):
    for operator in OPERATORS:
        if text.startswith(operator, position):
            return operator
    return ""


def tokenize(text):
    tokens = []
    position = 0
    while position < len(text):
        char = text[position]
        operator = operator_at(text, position)
        if char.isspace():
            position += 1
        elif char == "(" or char == ")":
            tokens.append(Token(char, char))
            position += 1
        elif operator != "":
            tokens.append(Token("operator", operator))
            position += len(operator)
        elif char == '"':
            end = text.find('"', position + 1)
            if end == -1:
                raise usage_error()
            tokens.append(Token("quoted", text[position + 1:end]))
            position = end + 1
        elif char in WORD_CHARS:
            end = position
            while end < len(text) and text[end] in WORD_CHARS:
                end += 1
            tokens.append(Token("word", text[position:end]))
            position = end
        else:
            raise usage_error()
    return tokens


class Node:
    """One node of a query. `kind` is and, or, not or compare."""

    def __init__(self, kind):
        self.kind = kind
        self.children = []
        self.field = ""
        self.operator = ""
        self.value = ""


def joined(kind, children):
    if len(children) == 1:
        return children[0]
    node = Node(kind)
    node.children = children
    return node


def check_comparison(field, operator, value):
    """Own fields and statuses are only known, and checked, when the project is read."""
    if field not in FIELDS:
        if not is_field_name(field):
            raise usage_error()
        return
    if operator == "~" and field not in ["title", "owner", "label"]:
        raise usage_error()
    if operator in ORDERINGS and field not in ORDERED_FIELDS:
        raise usage_error()
    if field in ["id", "priority", "needs"] and values.parse_number(value) == 0:
        raise usage_error()
    if field == "status" and not values.is_name(value):
        raise usage_error()
    if field in ["created", "updated"] and not values.is_date(value):
        raise usage_error()
    if field == "due" and not values.is_date(value) and (value != "none" or operator in ORDERINGS):
        raise usage_error()
    if field == "worked" and value != "0m" and parse_time(value) == 0:
        raise usage_error()
    if field == "blocked" and value != "yes" and value != "no":
        raise usage_error()


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.depth = 0

    def next_is(self, kind, text):
        if self.position >= len(self.tokens):
            return False
        token = self.tokens[self.position]
        return token.kind == kind and token.text == text

    def take(self):
        if self.position >= len(self.tokens):
            raise usage_error()
        token = self.tokens[self.position]
        self.position += 1
        return token

    def parse_or(self):
        children = [self.parse_and()]
        while self.next_is("word", "or"):
            self.position += 1
            children.append(self.parse_and())
        return joined("or", children)

    def parse_and(self):
        children = [self.parse_factor()]
        while self.next_is("word", "and"):
            self.position += 1
            children.append(self.parse_factor())
        return joined("and", children)

    def parse_factor(self):
        self.depth += 1
        if self.depth > 150:
            raise usage_error()
        if self.next_is("word", "not"):
            self.position += 1
            node = Node("not")
            node.children = [self.parse_factor()]
        elif self.next_is("(", "("):
            self.position += 1
            node = self.parse_or()
            if not self.next_is(")", ")"):
                raise usage_error()
            self.position += 1
        else:
            node = self.parse_comparison()
        self.depth -= 1
        return node

    def parse_comparison(self):
        field = self.take()
        operator = self.take()
        value = self.take()
        if field.kind != "word" or operator.kind != "operator":
            raise usage_error()
        if value.kind != "word" and value.kind != "quoted":
            raise usage_error()
        check_comparison(field.text, operator.text, value.text)
        node = Node("compare")
        node.field = field.text
        node.operator = operator.text
        node.value = value.text
        return node


def parse_query(text):
    parser = Parser(tokenize(text))
    node = parser.parse_or()
    if parser.position != len(parser.tokens):
        raise usage_error()
    return node
